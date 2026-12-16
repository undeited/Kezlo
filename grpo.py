#!/usr/bin/env python3
"""Pure-PyTorch GRPO alignment for Kezlo's exact KezloV2 base Transformer."""
from __future__ import annotations
import argparse
import json
import random
from pathlib import Path

import torch
import torch.nn.functional as F

from reward_model import load_reward_model
from rl_common import BASE_DIR, DATA_DIR, build_base_model, get_device, load_base_checkpoint, safe_encode


def load_prompts(path: Path) -> list[str]:
    prompts = []
    with path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            prompt = row.get("prompt") if isinstance(row, dict) else None
            if not isinstance(prompt, str) or not prompt.strip():
                raise ValueError(f"Missing non-empty prompt at {path}:{line_no}.")
            prompts.append(prompt.strip())
    if not prompts:
        raise ValueError(f"No prompts found in {path}.")
    return prompts


def generate_completion(model, prompt_ids: list[int], tokenizer, max_new_tokens: int, temperature: float, top_k: int = 32) -> list[int]:
    model.eval()
    block_size = int(model.block_size)
    prompt_ids = prompt_ids[-max(1, block_size - max_new_tokens):]
    output = list(prompt_ids)
    stop_ids = safe_encode("<END>", tokenizer)
    with torch.no_grad():
        for _ in range(min(max_new_tokens, block_size - len(output))):
            input_ids = torch.tensor([output[-block_size:]], dtype=torch.long, device=next(model.parameters()).device)
            logits, _ = model(input_ids)
            next_logits = logits[0, -1].float()
            if temperature <= 0:
                next_token = torch.argmax(next_logits, dim=-1, keepdim=True)
            else:
                next_logits = next_logits / max(float(temperature), 1e-4)
                if top_k > 0 and top_k < next_logits.numel():
                    values, _ = torch.topk(next_logits, top_k)
                    next_logits[next_logits < values[-1]] = float("-inf")
                probabilities = F.softmax(next_logits, dim=-1)
                next_token = torch.multinomial(probabilities, num_samples=1)
            token_id = int(next_token.item())
            output.append(token_id)
            if stop_ids and len(output) >= len(stop_ids) and output[-len(stop_ids):] == stop_ids:
                break
    return output


def pad_sequences(sequences: list[list[int]], pad_token_id: int, device):
    max_len = max(len(sequence) for sequence in sequences)
    input_ids = torch.full((len(sequences), max_len), int(pad_token_id), dtype=torch.long, device=device)
    attention_mask = torch.zeros((len(sequences), max_len), dtype=torch.long, device=device)
    for index, sequence in enumerate(sequences):
        input_ids[index, :len(sequence)] = torch.tensor(sequence, dtype=torch.long, device=device)
        attention_mask[index, :len(sequence)] = 1
    return input_ids, attention_mask


def generated_token_log_probs(model, input_ids, attention_mask, prompt_lengths, response_lengths):
    """Return a [batch, response-token] aligned log-prob tensor plus valid mask."""
    if input_ids.size(1) < 2:
        raise ValueError("Sequences must contain at least two tokens.")
    logits, _ = model(input_ids[:, :-1], attention_mask=attention_mask[:, :-1])
    log_probs = F.log_softmax(logits.float(), dim=-1)
    targets = input_ids[:, 1:]
    token_log_probs = log_probs.gather(-1, targets.unsqueeze(-1)).squeeze(-1)
    positions = torch.arange(targets.size(1), device=input_ids.device).unsqueeze(0)
    first_generated_prediction = prompt_lengths.unsqueeze(1) - 1
    final_generated_prediction = prompt_lengths.unsqueeze(1) + response_lengths.unsqueeze(1) - 2
    generated_mask = (
        (positions >= first_generated_prediction)
        & (positions <= final_generated_prediction)
        & attention_mask[:, 1:].bool()
    )
    return token_log_probs, generated_mask


def compute_grpo_loss(new_log_probs, old_log_probs, ref_log_probs, advantages, generated_mask, clip_epsilon: float, beta: float):
    # Ratio and clipped surrogate are computed per generated token.
    log_ratio = (new_log_probs - old_log_probs).clamp(min=-20.0, max=20.0)
    ratio = torch.exp(log_ratio)
    advantage_tokens = advantages.unsqueeze(1).expand_as(ratio)
    unclipped = ratio * advantage_tokens
    clipped = torch.clamp(ratio, 1.0 - clip_epsilon, 1.0 + clip_epsilon) * advantage_tokens
    policy_loss = -torch.minimum(unclipped, clipped)[generated_mask].mean()

    # Non-negative per-token k3 estimate of KL(policy || reference).
    ref_delta = (ref_log_probs - new_log_probs).clamp(min=-20.0, max=20.0)
    kl_tokens = torch.exp(ref_delta) - ref_delta - 1.0
    mean_kl = kl_tokens[generated_mask].mean()
    return policy_loss + beta * mean_kl, policy_loss.detach(), mean_kl.detach()


def rollout_for_prompt(prompt: str, policy_model, reward_model, tokenizer, group_size: int, max_new_tokens: int, temperature: float, top_k: int, device):
    prefix = f"User: {prompt.strip()}\nKezlo: "
    prompt_ids = safe_encode(prefix, tokenizer)
    completions = []
    seen = set()
    effective_prompt = prompt_ids[-max(1, policy_model.block_size - max_new_tokens):]
    # Resample duplicates so each prompt gets a genuinely distinct group when
    # the model's sampling distribution permits it.
    for attempt in range(max(group_size * 12, group_size)):
        sample_temperature = max(float(temperature), 0.55) + min(attempt, 8) * 0.04
        sequence = generate_completion(policy_model, prompt_ids, tokenizer, max_new_tokens, sample_temperature, top_k)
        completion_key = tuple(sequence[len(effective_prompt):])
        if completion_key and completion_key not in seen:
            seen.add(completion_key)
            completions.append(sequence)
        if len(completions) >= group_size:
            break
    if len(completions) < group_size:
        raise RuntimeError(
            f"Could only sample {len(completions)} distinct completions for a group of {group_size}. "
            "Increase max_new_tokens or temperature and retry."
        )
    # Use the exact prompt length after generate_completion truncates to fit
    # the response budget and model context window.
    prompt_lengths = [len(effective_prompt) for _ in completions]
    response_lengths = [max(1, len(sequence) - prompt_len) for sequence, prompt_len in zip(completions, prompt_lengths)]
    encoded, masks = pad_sequences(completions, tokenizer.stoi.get("\n", 0), device)
    with torch.no_grad():
        rewards = reward_model(encoded, masks)
    mean = rewards.mean()
    std = rewards.std(unbiased=False)
    advantages = (rewards - mean) / (std + 1e-8)
    return completions, prompt_lengths, response_lengths, rewards, advantages


def train(args):
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    if args.threads:
        torch.set_num_threads(args.threads)
    device = get_device(args.device)
    base_checkpoint, config = load_base_checkpoint()
    policy_model, tokenizer, config = build_base_model(base_checkpoint, config, device)
    ref_model, _, _ = build_base_model(base_checkpoint, config, device)
    ref_model.eval()
    for parameter in ref_model.parameters():
        parameter.requires_grad_(False)
    reward_model, reward_payload = load_reward_model(args.reward_checkpoint, device)
    for parameter in reward_model.parameters():
        parameter.requires_grad_(False)
    reward_model.eval()

    prompts = load_prompts(Path(args.prompts))
    optimizer = torch.optim.AdamW(policy_model.parameters(), lr=args.learning_rate, weight_decay=args.weight_decay)
    all_step = 0
    policy_model.eval()
    for epoch in range(1, args.epochs + 1):
        random.shuffle(prompts)
        for start in range(0, len(prompts), args.prompt_batch_size):
            prompt_batch = prompts[start:start + args.prompt_batch_size]
            all_sequences = []
            all_prompt_lengths = []
            all_response_lengths = []
            all_advantages = []
            all_rewards = []
            for prompt in prompt_batch:
                sequences, p_lengths, r_lengths, rewards, advantages = rollout_for_prompt(
                    prompt, policy_model, reward_model, tokenizer,
                    args.group_size, args.max_new_tokens, args.temperature,
                    args.top_k, device,
                )
                all_sequences.extend(sequences)
                all_prompt_lengths.extend(p_lengths)
                all_response_lengths.extend(r_lengths)
                all_advantages.extend(advantages.detach().cpu().tolist())
                all_rewards.extend(rewards.detach().cpu().tolist())

            input_ids, attention_mask = pad_sequences(all_sequences, tokenizer.stoi.get("\n", 0), device)
            prompt_lengths = torch.tensor(all_prompt_lengths, dtype=torch.long, device=device)
            response_lengths = torch.tensor(all_response_lengths, dtype=torch.long, device=device)
            advantages = torch.tensor(all_advantages, dtype=torch.float32, device=device)
            # Store behavior-policy log-probabilities before the optimizer update.
            with torch.no_grad():
                old_log_probs, generated_mask = generated_token_log_probs(policy_model, input_ids, attention_mask, prompt_lengths, response_lengths)
                ref_log_probs, _ = generated_token_log_probs(ref_model, input_ids, attention_mask, prompt_lengths, response_lengths)

            # This is a full-sequence differentiable policy pass; model.eval()
            # disables dropout but does not disable autograd.
            new_log_probs, generated_mask = generated_token_log_probs(policy_model, input_ids, attention_mask, prompt_lengths, response_lengths)
            if not generated_mask.any():
                raise RuntimeError("Rollout produced no generated tokens; increase max_new_tokens.")
            loss, policy_loss, kl_value = compute_grpo_loss(
                new_log_probs, old_log_probs, ref_log_probs, advantages,
                generated_mask, args.clip_epsilon, args.beta,
            )
            optimizer.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(policy_model.parameters(), args.max_grad_norm)
            optimizer.step()
            all_step += 1
            print(
                f"[GRPO] epoch={epoch} step={all_step} reward={sum(all_rewards)/max(len(all_rewards),1):.4f} "
                f"policy_loss={float(policy_loss):.4f} kl={float(kl_value):.6f}",
                flush=True,
            )

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    torch.save({
        "model_state": policy_model.state_dict(),
        "vocab_size": tokenizer.vocab_size,
        "n_embd": config["n_embd"],
        "n_head": config["n_head"],
        "n_layer": config["n_layer"],
        "block_size": config["block_size"],
        "alignment": {"algorithm": "GRPO", "group_size": args.group_size, "beta": args.beta, "clip_epsilon": args.clip_epsilon, "steps": all_step, "reward_checkpoint": str(Path(args.reward_checkpoint).name), "device": str(device)},
    }, output)
    print(f"[GRPO] Saved aligned policy weights to {output}.")


def main():
    parser = argparse.ArgumentParser(description="Align Kezlo with pure PyTorch GRPO (no critic network).")
    parser.add_argument("--prompts", default=str(DATA_DIR / "grpo_prompts.jsonl"))
    parser.add_argument("--reward-checkpoint", default=str(DATA_DIR / "reward_model.pt"))
    parser.add_argument("--output", default=str(DATA_DIR / "aligned_model.pt"))
    parser.add_argument("--epochs", type=int, default=1)
    parser.add_argument("--prompt-batch-size", type=int, default=1)
    parser.add_argument("--group-size", type=int, default=4)
    parser.add_argument("--max-new-tokens", type=int, default=32)
    parser.add_argument("--temperature", type=float, default=0.9)
    parser.add_argument("--top-k", type=int, default=32)
    parser.add_argument("--learning-rate", type=float, default=5e-7)
    parser.add_argument("--weight-decay", type=float, default=0.01)
    parser.add_argument("--clip-epsilon", type=float, default=0.2)
    parser.add_argument("--beta", type=float, default=0.04)
    parser.add_argument("--max-grad-norm", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--device", default="auto")
    args = parser.parse_args()
    if args.epochs < 1 or args.prompt_batch_size < 1 or args.group_size < 2 or args.max_new_tokens < 1:
        parser.error("epochs, prompt-batch-size, and max-new-tokens must be positive; group-size must be >= 2")
    base_cfg = load_base_checkpoint()[1]
    if args.max_new_tokens >= base_cfg["block_size"]:
        parser.error("max-new-tokens must be smaller than the base model block size")
    train(args)

if __name__ == "__main__":
    main()
