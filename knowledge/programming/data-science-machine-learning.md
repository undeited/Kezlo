# Data Science and Machine Learning

## Data workflow
A disciplined workflow defines the question, identifies data provenance, checks permissions, explores data quality, cleans records, selects features, builds a baseline, validates results, communicates uncertainty, and monitors behavior after deployment.

## Data quality
Check missing values, duplicates, invalid ranges, inconsistent categories, time zones, outliers, label errors, sampling bias, and changes in data definitions. Preserve raw data where appropriate and document every transformation.

## Statistics
A population is the full group of interest; a sample is the observed subset. Descriptive statistics summarize data. Inferential statistics estimate population properties under assumptions. Confidence intervals communicate uncertainty. A p-value is not the probability that a hypothesis is true.

## Machine learning types
Supervised learning uses labeled examples. Unsupervised learning finds structure without target labels. Reinforcement learning learns behavior from interaction and reward signals. Classification predicts categories; regression predicts numeric values; clustering groups examples.

## Training and evaluation
Split data into training, validation, and test sets according to the problem and time structure. Avoid leakage: information unavailable at prediction time must not enter training features. Select metrics appropriate to the task. Accuracy can mislead on imbalanced datasets; consider precision, recall, F1, ROC-AUC, or PR-AUC where appropriate.

## Neural networks
A neural network applies learned transformations to input data. Training minimizes a loss using gradient-based optimization and backpropagation. Learning rate, batch size, model capacity, initialization, regularization, and data quality influence results. Monitor both training and validation metrics for overfitting.

## Transformers
Transformers use attention to combine information across token positions. Embeddings represent tokens as vectors; positional information helps the model represent order. Attention computes query-key similarity and uses it to combine value vectors. Large language models predict tokens autoregressively during generation.

## Retrieval-augmented generation
RAG retrieves relevant documents and supplies them as context to a language model. It can improve grounding and provide traceable source references, but cannot guarantee correctness. Retrieval quality depends on document quality, chunking, indexing, query formulation, and ranking. The model may ignore or misinterpret context.

## Responsible use
Check privacy, consent, bias, security, robustness, and impact. Do not use model confidence as proof of correctness. Keep humans involved in consequential decisions and document limitations.
