(function () {
    "use strict";

    if (window.__KEZLO_SCRIPT_LOADED__) return;
    window.__KEZLO_SCRIPT_LOADED__ = true;

    document.addEventListener('click', event => {
        const link = event.target instanceof Element ? event.target.closest('a[href]') : null;
        if (link && link.target && link.target.toLowerCase() !== '_self') link.target = '_self';
    }, true);

    const enforceSingleTabLinks = () => {
        document.querySelectorAll('a[target]').forEach(link => {
            if (link.target.toLowerCase() !== '_self') link.target = '_self';
        });
    };

    enforceSingleTabLinks();
    new MutationObserver(enforceSingleTabLinks).observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ['target'] });

    const STORAGE_KEYS = {
        LOCAL_SESSIONS: 'kezlo_local_sessions',
        ACTIVE_SESSION_ID: 'kezlo_active_session_id',
        USER_AVATAR: 'kezlo_user_avatar',
        THEME: 'kezlo_theme'
    };

    const LEGACY_STORAGE_KEY_MIGRATIONS = [
        ['kezlo_local_sessions', '\x61\x73\x70\x65\x6e_local_sessions'],
        ['kezlo_active_session_id', '\x61\x73\x70\x65\x6e_active_session_id'],
        ['kezlo_user_avatar', '\x61\x73\x70\x65\x6e_user_avatar'],
        ['kezlo-supabase-auth', '\x61\x73\x70\x65\x6e-supabase-auth'],
        ['kezlo_tools_workspace_id', '\x61\x73\x70\x65\x6e_tools_workspace_id'],
        ['kezlo_auth_token', '\x61\x73\x70\x65\x6e_auth_token'],
        ['kezlo_auth_user', '\x61\x73\x70\x65\x6e_auth_user']
    ];

    try {
        for (const [currentKey, previousKey] of LEGACY_STORAGE_KEY_MIGRATIONS) {
            if (localStorage.getItem(currentKey) === null) {
                const previousValue = localStorage.getItem(previousKey);
                if (previousValue !== null) localStorage.setItem(currentKey, previousValue);
            }
            localStorage.removeItem(previousKey);
        }
    } catch (_) {
    }

    let currentUser = null;
    let supabaseSession = null;
    let supabaseClient = null;
    let supabaseAuthInitialized = false;
    let sessions = [];
    let activeSessionId = null;
    let isGenerating = false;
    let activeAbortController = null;
    let webSearchEnabled = false;
    let authModalMode = 'login';
    let internetConnection = {
        state: navigator.onLine === false ? 'offline' : 'checking',
        localServer: 'checking',
        checkedAt: null
    };
    let networkToastTimer = null;
    let pendingChatImageDataUrl = '';
    let pendingChatImageName = '';

    const RESERVED_USERNAMES = new Set([
        'admin', 'administrator', 'root', 'system', 'support', 'moderator', 'mod',
        'staff', 'owner', 'superuser', 'service', 'security', 'official', 'kezlo',
        'api', 'webmaster', 'null', 'undefined', 'administrator', 'operator',
        'sysadmin', 'helpdesk', 'billing', 'contact', 'abuse', 'postmaster'
    ]);

    function isReservedUsername(username) {
        const normalized = String(username || '').trim().toLowerCase();
        if (RESERVED_USERNAMES.has(normalized)) return true;
        return /^(admin|administrator|root|system|support|moderator|mod|staff|owner|superuser|service|security|official|kezlo|api|webmaster|operator|sysadmin|helpdesk|billing|contact|abuse|postmaster)(?:[0-9]+|[_.-].*)$/.test(normalized);
    }

    const COPY_ICON_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>';
    const DOWNLOAD_ICON_SVG = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><path d="m7 10 5 5 5-5"></path><path d="M12 15V3"></path></svg>';
    const CHECK_ICON_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg>';
    const EDIT_ICON_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"></path><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"></path></svg>';
    const REGEN_ICON_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 4 23 10 17 10"></polyline><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"></path></svg>';
    const EYE_ICON_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path><circle cx="12" cy="12" r="3"></circle></svg>';
    const EYE_OFF_ICON_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"></path><line x1="1" y1="1" x2="23" y2="23"></line></svg>';
    const PLUS_ICON_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="12" y1="5" x2="12" y2="19"></line><line x1="5" y1="12" x2="19" y2="12"></line></svg>';
    const GLOBE_ICON_SVG = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><line x1="2" y1="12" x2="22" y2="12"></line><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"></path></svg>';
    const CLOSE_SMALL_SVG = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>';

    function injectDynamicStyles() {
        if (document.getElementById('kezlo-dynamic-action-styles')) return;
        const style = document.createElement('style');
        style.id = 'kezlo-dynamic-action-styles';
        style.textContent = `
        .auth-modal-backdrop:not(.open) {
            pointer-events: none !important;
            visibility: hidden !important;
        }
        .message-actions.user-actions {
            align-self: flex-end;
            padding-left: 0;
            padding-right: 4px;
        }
        .message-actions.kezlo-actions {
            align-self: flex-start;
            padding-left: 4px;
        }
        .inline-edit-box {
            align-self: flex-end;
            width: 100%;
            max-width: min(85%, 560px);
            background: var(--bg-elevated, rgb(40, 40, 40));
            border: 1px solid var(--border-default, rgb(58, 58, 58));
            border-radius: 14px;
            padding: 10px 12px;
            display: flex;
            flex-direction: column;
            gap: 8px;
        }
        .inline-edit-textarea {
            width: 100%;
            min-height: 60px;
            background: transparent;
            border: none;
            color: var(--text-bright, rgb(255, 255, 255));
            font-family: inherit;
            font-size: 14px;
            line-height: 1.45;
            resize: vertical;
            outline: none;
        }
        .inline-edit-controls {
            display: flex;
            justify-content: flex-end;
            gap: 8px;
        }
        .inline-edit-btn {
            padding: 5px 12px;
            border-radius: 8px;
            font-size: 12.5px;
            font-weight: 500;
            cursor: pointer;
            border: 1px solid var(--border-default, rgb(58, 58, 58));
        }
        .inline-edit-btn.cancel {
            background: transparent;
            color: var(--text-secondary, rgb(185, 185, 185));
        }
        .inline-edit-btn.save {
            background: var(--accent-light, rgb(225, 225, 225));
            color: var(--accent-dark, rgb(24, 24, 24));
            border-color: transparent;
        }
    `;
        document.head.appendChild(style);
    }

    function ensureWebSearchToolUI() {
        const inputFooter = document.querySelector('.input-footer');
        if (!inputFooter) return;

        let leftGroup = inputFooter.querySelector('.input-tools-left');
        if (!leftGroup) {
            leftGroup = document.createElement('div');
            leftGroup.className = 'input-tools-left';
            inputFooter.insertBefore(leftGroup, inputFooter.firstChild);
        }

        let wrapper = leftGroup.querySelector('.plus-menu-wrapper');
        if (!wrapper) {
            wrapper = document.createElement('div');
            wrapper.className = 'plus-menu-wrapper';
            leftGroup.appendChild(wrapper);
        }

        let plusBtn = document.getElementById('plusToolBtn') || wrapper.querySelector('.plus-tool-btn');
        if (!plusBtn) {
            plusBtn = document.createElement('button');
            plusBtn.type = 'button';
            plusBtn.id = 'plusToolBtn';
            plusBtn.className = 'plus-tool-btn';
            plusBtn.title = 'Tools';
            plusBtn.setAttribute('aria-label', 'Tools');
            plusBtn.innerHTML = PLUS_ICON_SVG;
            wrapper.appendChild(plusBtn);
        }

        let popover = document.getElementById('plusPopoverMenu') || wrapper.querySelector('.plus-popover-menu');
        if (!popover) {
            popover = document.createElement('div');
            popover.id = 'plusPopoverMenu';
            popover.className = 'plus-popover-menu';
            popover.hidden = true;
            wrapper.appendChild(popover);
        }

        let searchItem = document.getElementById('webSearchMenuItem') || popover.querySelector('.plus-menu-item');
        if (!searchItem) {
            searchItem = document.createElement('button');
            searchItem.type = 'button';
            searchItem.id = 'webSearchMenuItem';
            searchItem.className = 'plus-menu-item';
            searchItem.innerHTML = `${GLOBE_ICON_SVG}<span>Web Search</span>`;
            popover.appendChild(searchItem);
        }

        let cloneItem = document.getElementById('cloneWebsiteMenuItem');
        if (!cloneItem) {
            cloneItem = document.createElement('button');
            cloneItem.type = 'button';
            cloneItem.id = 'cloneWebsiteMenuItem';
            cloneItem.className = 'plus-menu-item';
            cloneItem.innerHTML = '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"></rect><path d="M3 9h18M8 4v5"></path><path d="m8 15 2 2 5-5"></path></svg><span>Clone Website</span>';
            popover.appendChild(cloneItem);
        }
        ensureCloneWebsiteDialog();

        let pill = document.getElementById('activeToolPill') || leftGroup.querySelector('.active-tool-pill');
        if (!pill) {
            pill = document.createElement('button');
            pill.type = 'button';
            pill.id = 'activeToolPill';
            pill.className = 'active-tool-pill';
            pill.hidden = !webSearchEnabled;
            pill.title = 'Disable Web Search';
            pill.innerHTML = `${GLOBE_ICON_SVG}<span>Web Search</span><span class="pill-close-icon">${CLOSE_SMALL_SVG}</span>`;
            leftGroup.appendChild(pill);
        }
    }

    function ensureCloneWebsiteDialog() {
        if (document.getElementById('cloneWebsiteDialog')) return;
        const dialog = document.createElement('div');
        dialog.id = 'cloneWebsiteDialog';
        dialog.className = 'clone-website-overlay';
        dialog.hidden = true;
        dialog.innerHTML = `<section class="clone-website-panel" role="dialog" aria-modal="true" aria-labelledby="cloneWebsiteTitle"><header><div><h2 id="cloneWebsiteTitle">Clone Website</h2><p>Export a public website into a downloadable ZIP.</p></div><button type="button" class="clone-close-btn" id="cloneWebsiteClose" aria-label="Close">×</button></header><label for="cloneWebsiteUrl">Website URL</label><input id="cloneWebsiteUrl" type="url" placeholder="https://example.com" autocomplete="url"><label for="cloneWebsiteMode">Cloning mode</label><select id="cloneWebsiteMode"><option value="hosted">Standard hosted scan</option><option value="browser">Full browser capture (hosted Chromium)</option></select><label class="clone-consent"><input id="cloneWebsiteConsent" type="checkbox"><span>I own this website or have permission to download and reproduce its public files.</span></label><p class="clone-website-note">Browser capture renders pages, executes JavaScript, records public GET/HEAD network responses, scrolls for lazy-loaded assets, and follows same-site links. The browser runs on a hosted Chromium provider; Kezlo connects to it over a secure WebSocket, so no Chromium binary is installed or downloaded on your device or Vercel. Configure KEZLO_BROWSER_WS_ENDPOINT in the server environment. The Playwright Python client stays in Kezlo, but the browser itself runs remotely. Vercel browser exports are size-limited by its function response cap. Neither mode can copy server-side code, databases, secrets, private/authenticated pages, or inaccessible resources.</p><div id="cloneWebsiteStatus" class="clone-website-status" aria-live="polite"></div><button type="button" id="cloneWebsiteStart" class="clone-start-btn">Download website ZIP</button></section>`;
        document.body.appendChild(dialog);
    }

    async function runWebsiteClone() {
        const urlInput = document.getElementById('cloneWebsiteUrl');
        const consent = document.getElementById('cloneWebsiteConsent');
        const status = document.getElementById('cloneWebsiteStatus');
        const start = document.getElementById('cloneWebsiteStart');
        const url = urlInput?.value.trim() || '';
        if (!/^https?:\/\//i.test(url)) {
            status.textContent = 'Enter a complete URL beginning with https:// or http://.';
            return;
        }
        if (!consent?.checked) {
            status.textContent = 'Confirm that you own the website or have permission to export it.';
            return;
        }
        start.disabled = true;
        status.textContent = document.getElementById('cloneWebsiteMode')?.value === 'browser' ? 'Connecting to hosted Chromium, then rendering pages and capturing public network resources…' : 'Scanning page links, stylesheets, and script URLs, then downloading discovered public files…';
        try {
            const response = await fetch(settingsEndpoint('/kezloapi/v1/clone-website'), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ url, mode: document.getElementById('cloneWebsiteMode')?.value || 'hosted' })
            });
            const responseText = await response.text();
            let result;
            try {
                result = responseText ? JSON.parse(responseText) : {};
            } catch {
                const fallback = responseText.replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 240);
                const detail = fallback || 'The server returned a non-JSON response.';
                throw new Error(`Website export failed (HTTP ${response.status}). ${detail}`);
            }
            if (!response.ok || !result.ok || !result.zip_base64) {
                throw new Error(result.error || `Website export failed (HTTP ${response.status}).`);
            }
            const binary = atob(result.zip_base64);
            const bytes = new Uint8Array(binary.length);
            for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
            const blob = new Blob([bytes], { type: 'application/zip' });
            const objectUrl = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = objectUrl;
            link.download = result.filename || 'website-clone.zip';
            document.body.appendChild(link);
            link.click();
            link.remove();
            window.setTimeout(() => URL.revokeObjectURL(objectUrl), 30000);
            const warningText = result.warnings?.length ? ` ${result.warnings.length} files/pages were skipped or could not be read.` : '';
            const browserText = result.browser_engine ? ` using ${result.browser_engine} ${result.browser_version || ''}` : '';
            status.textContent = `ZIP downloaded: ${result.files} files across ${result.pages || 1} page(s) and ${result.hosts || 1} host(s) (${(result.bytes / 1048576).toFixed(2)} MB)${browserText}.${warningText}`;
        } catch (error) {
            status.textContent = error.message || 'Website export failed.';
        } finally {
            start.disabled = false;
        }
    }

    function loadLocalJSON(key, fallback) {
        try {
            const raw = localStorage.getItem(key);
            return raw ? JSON.parse(raw) : fallback;
        } catch (_) {
            return fallback;
        }
    }

    function saveLocalJSON(key, value) {
        try {
            localStorage.setItem(key, JSON.stringify(value));
        } catch (_) {
        }
    }

    function clearGuestStorage() {
        try {
            localStorage.removeItem(STORAGE_KEYS.LOCAL_SESSIONS);
            localStorage.removeItem(STORAGE_KEYS.ACTIVE_SESSION_ID);
        } catch (_) {
        }
    }

    function getSupabaseClient() {
        if (supabaseClient) return supabaseClient;
        const config = window.KEZLO_SUPABASE_CONFIG || {};
        if (!config.url || !config.anonKey || /YOUR_PROJECT_REF|YOUR_SUPABASE_/i.test(`${config.url} ${config.anonKey}`)) return null;
        if (!window.supabase || typeof window.supabase.createClient !== 'function') return null;

        supabaseClient = window.supabase.createClient(config.url, config.anonKey, {
            auth: {
                persistSession: true,
                autoRefreshToken: true,
                detectSessionInUrl: false,
                storageKey: 'kezlo-supabase-auth'
            }
        });
        return supabaseClient;
    }

    function getSupabaseSetupMessage() {
        const config = window.KEZLO_SUPABASE_CONFIG || {};
        if (!config.url || !config.anonKey || /YOUR_PROJECT_REF|YOUR_SUPABASE_/i.test(`${config.url} ${config.anonKey}`)) {
            return 'Supabase is not configured yet. Add your Supabase project URL and publishable/anon key to js/supabase-config.js.';
        }
        if (!window.supabase || typeof window.supabase.createClient !== 'function') {
            return 'The Supabase client library could not load. Check your internet connection and refresh Kezlo.';
        }
        return 'Supabase is unavailable. Check your project URL, publishable/anon key, and internet connection.';
    }

    function isAuthenticated() {
        return Boolean(currentUser?.id && supabaseSession?.access_token);
    }

    function getAuthCredentials() {
        if (!isAuthenticated()) return null;
        return {
            p_user_id: currentUser.id,
            p_token: supabaseSession.access_token
        };
    }

    async function executeAccountRpc(fnName, params = {}) {
        const client = getSupabaseClient();
        const userId = supabaseSession?.user?.id || currentUser?.id;
        if (!client || !userId || !supabaseSession?.access_token) {
            return { data: null, error: { message: 'Please sign in to your Kezlo account.' } };
        }

        try {
            let result;
            if (fnName === 'get_user_sessions') {
                result = await client
                    .from('kezlo_chat_sessions')
                    .select('id,title,messages,updated_at')
                    .eq('user_id', userId)
                    .order('updated_at', { ascending: false });
                return { data: result.data || [], error: result.error || null };
            }

            if (fnName === 'upsert_user_session') {
                result = await client.from('kezlo_chat_sessions').upsert({
                    id: String(params.p_id || ''),
                    user_id: userId,
                    title: String(params.p_title || 'Untitled chat').slice(0, 160),
                    messages: Array.isArray(params.p_messages) ? params.p_messages : [],
                    updated_at: new Date().toISOString()
                }, { onConflict: 'user_id,id' });
                return { data: result.data || null, error: result.error || null };
            }

            if (fnName === 'delete_user_session') {
                result = await client
                    .from('kezlo_chat_sessions')
                    .delete()
                    .eq('user_id', userId)
                    .eq('id', String(params.p_id || ''));
                return { data: result.data || null, error: result.error || null };
            }

            if (fnName === 'get_user_avatar') {
                result = await client
                    .from('kezlo_profiles')
                    .select('avatar_data_url')
                    .eq('id', userId)
                    .maybeSingle();
                return { data: result.data?.avatar_data_url || null, error: result.error || null };
            }

            if (fnName === 'update_user_avatar') {
                const avatar = String(params.p_avatar_url || '');
                if (avatar.length > 1_000_000) {
                    return { data: null, error: { message: 'That profile image is too large. Choose a smaller image.' } };
                }
                result = await client
                    .from('kezlo_profiles')
                    .update({ avatar_data_url: avatar || null })
                    .eq('id', userId);
                return { data: result.data || null, error: result.error || null };
            }

            return { data: null, error: { message: `Unknown Supabase account operation: ${fnName}` } };
        } catch (error) {
            return { data: null, error: { message: error?.message || 'Supabase request failed.' } };
        }
    }

    async function hydrateSupabaseSession(session, syncRemoteData = true) {
        supabaseSession = session || null;
        if (!session?.user) {
            currentUser = null;
            sessions = [];
            activeSessionId = null;
            localStorage.removeItem(STORAGE_KEYS.USER_AVATAR);
            clearGuestStorage();
            applyAvatarToUI(null);
            updateAccountUI();
            renderSessionList();
            renderActiveConversation();
            return;
        }

        const client = getSupabaseClient();
        const { data: profile, error } = await client
            .from('kezlo_profiles')
            .select('username,avatar_data_url')
            .eq('id', session.user.id)
            .maybeSingle();

        if (error || !profile) {
            const detail = error?.message ? ` (${error.message})` : '';
            throw new Error(`Kezlo's Supabase schema is not ready. Run supabase/schema.sql in the Supabase SQL Editor and try again${detail}`);
        }

        const metadataUsername = session.user.user_metadata?.username;
        const username = profile.username || metadataUsername || 'Kezlo user';
        currentUser = { id: session.user.id, username };
        activeSessionId = localStorage.getItem(STORAGE_KEYS.ACTIVE_SESSION_ID) || null;

        if (profile?.avatar_data_url) {
            localStorage.setItem(STORAGE_KEYS.USER_AVATAR, profile.avatar_data_url);
            applyAvatarToUI(profile.avatar_data_url);
        } else {
            localStorage.removeItem(STORAGE_KEYS.USER_AVATAR);
            applyAvatarToUI(null);
        }

        updateAccountUI();
        if (syncRemoteData) {
            await Promise.all([syncSessionsFromAccount(), syncAvatarFromAccount()]);
        }
    }

    async function initializeSupabaseAuth() {
        const client = getSupabaseClient();
        if (!client) {
            supabaseAuthInitialized = true;
            updateAccountUI();
            return;
        }
        if (supabaseAuthInitialized) return;
        supabaseAuthInitialized = true;

        client.auth.onAuthStateChange((event, session) => {
            supabaseSession = session || null;
            if (!session) {
                void hydrateSupabaseSession(null, false);
                return;
            }
            if (event === 'SIGNED_IN' || event === 'INITIAL_SESSION' || event === 'USER_UPDATED') {
                window.setTimeout(() => {
                    hydrateSupabaseSession(session).catch(() => {});
                }, 0);
            }
        });

        const { data, error } = await client.auth.getSession();
        if (error) return;
        await hydrateSupabaseSession(data?.session || null);
    }

    function formatMathNumber(n) {
        if (Math.abs(n) < 1e-10) return '0';
        return String(Number(n.toFixed(6)));
    }

    function evaluateMathExpression(expr) {
        const sanitized = expr.replace(/×/g, '*').replace(/÷/g, '/').replace(/\^/g, '**');
        if (!/^[0-9+\-*/().\s]+$/.test(sanitized)) return null;
        if (!/[+\-*/]/.test(sanitized)) return null;
        try {
            const result = Function(`"use strict"; return (${sanitized});`)();
            if (typeof result !== 'number' || !Number.isFinite(result)) return null;
            return Number(result.toFixed(6));
        } catch (_) {
            return null;
        }
    }

    function trySolveMath(rawInput) {
        const cleaned = rawInput
            .trim()
            .replace(/^(?:what\s+is|what's|calculate|solve|evaluate|compute)\s+/i, '')
            .replace(/\?+$/, '')
            .trim();

        const pctMatch = cleaned.match(/^(-?\d+(?:\.\d+)?)\s*%\s*(?:of|\*)\s*(-?\d+(?:\.\d+)?)$/i);
        if (pctMatch) {
            const pct = parseFloat(pctMatch[1]);
            const base = parseFloat(pctMatch[2]);
            return `${formatMathNumber(pct)}% of ${formatMathNumber(base)} = **${formatMathNumber((pct / 100) * base)}**`;
        }

        const arith = evaluateMathExpression(cleaned);
        if (arith !== null) {
            return `${cleaned} = **${arith}**`;
        }

        const linMatch = cleaned.match(/^([+-]?\d*(?:\.\d+)?)x\s*([+-]\s*\d+(?:\.\d+)?)?\s*=\s*([+-]?\d+(?:\.\d+)?)$/i);
        if (linMatch) {
            const mRaw = linMatch[1];
            const m = mRaw === '' || mRaw === '+' ? 1 : mRaw === '-' ? -1 : parseFloat(mRaw);
            const c = linMatch[2] ? parseFloat(linMatch[2].replace(/\s+/g, '')) : 0;
            const rhs = parseFloat(linMatch[3]);
            if (m !== 0 && Number.isFinite(m) && Number.isFinite(c) && Number.isFinite(rhs)) {
                const x = (rhs - c) / m;
                return `Solving \`${cleaned}\`:\n1. ${formatMathNumber(m)}x = ${formatMathNumber(rhs - c)}\n2. **x = ${formatMathNumber(x)}**`;
            }
        }

        return null;
    }

    async function tryDefineWord(query) {
        const match = query.trim().match(/^(?:define|definition\s+of|meaning\s+of|what\s+does)\s+["']?([a-zA-Z\-]{2,32})["']?(?:\s+mean)?\??$/i);
        if (!match) return null;
        try {
            const base = window.location.protocol === 'file:'
                ? 'http://127.0.0.1:8000/kezloapi/v1/knowledge/search'
                : '/kezloapi/v1/knowledge/search';
            const response = await fetch(`${base}?q=${encodeURIComponent(match[1])}`);
            if (!response.ok) return null;
            const payload = await response.json();
            const first = payload?.results?.[0];
            return first ? `**${match[1]}**\n\n${first.excerpt}\n\n*Local source: ${first.source}*` : null;
        } catch (_) {
            return null;
        }
    }

    async function searchWeb(query) {
        const searchUrl = window.location.protocol === 'file:'
            ? 'http://127.0.0.1:8000/kezloapi/v1/search'
            : '/kezloapi/v1/search';

        const controller = new AbortController();
        const timeoutId = window.setTimeout(() => controller.abort(), 10000);
        try {
            const res = await fetch(searchUrl, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ query }),
                signal: controller.signal
            });
            if (!res.ok) return null;
            const data = await res.json();
            return data?.result || null;
        } catch (_) {
            return null;
        } finally {
            window.clearTimeout(timeoutId);
        }
    }

    const GREETING_REPLIES = [
        "Hello! Ask me anything—coding, science, history, math, writing, or click + to search the web.",
        "Hi there! What is on your mind today?",
        "Hey! Ready whenever you are."
    ];

    function matchQuickConversationalReply(input) {
        const cleaned = input.trim().toLowerCase().replace(/[!.,?]+$/g, '').trim();
        if (/^(test|testing|test kezlo|testing kezlo|ping)$/.test(cleaned)) {
            return "Test received. Kezlo is responding and ready for your next prompt.";
        }
        if (/^(hi+|hello+|hey+|yo+|sup+|what'?s\s*up|howdy|greetings)$/.test(cleaned)) {
            return GREETING_REPLIES[Math.floor(Math.random() * GREETING_REPLIES.length)];
        }
        if (/^(who\s+are\s+you|what\s+are\s+you|what\s+is\s+kezlo)$/.test(cleaned)) {
            return "I am Kezlo, a custom neural network and AI assistant built from scratch.";
        }
        if (/^(who\s+(made|created|built|programmed)\s+you)$/.test(cleaned)) {
            return "Barry built me from scratch.";
        }
        return null;
    }

    function isWeatherQuestion(input) {
        return /\b(weather|forecast|temperature|temps?|rainfall|snowfall|wind speed|humidity|chance of rain)\b/i.test(String(input || ''));
    }

    function extractWeatherLocation(input) {
        const value = String(input || '').trim();
        const match = value.match(/\b(?:weather|forecast|temperature|temp|rain|snow|wind|humidity)\b[\s\S]{0,55}?\b(?:in|for|at|near)\s+(.+?)(?=[?!]|$)/i);
        if (match) return match[1].replace(/\b(?:right now|currently|today|tonight|tomorrow)\b/ig, '').replace(/[?.!,;]+$/, '').trim();
        const cityFirst = value.match(/\b(?:in|for|at|near)\s+([A-Za-z][A-Za-z .'-]{1,70}(?:,\s*[A-Za-z]{2,}|\s+[A-Z]{2})?)(?:[?.!,;]|$)/);
        return cityFirst ? cityFirst[1].trim() : '';
    }

    async function searchWeather(location) {
        const endpoint = window.location.protocol === 'file:'
            ? 'http://127.0.0.1:8000/kezloapi/v1/weather'
            : '/kezloapi/v1/weather';
        const controller = new AbortController();
        const timeoutId = window.setTimeout(() => controller.abort(), 22000);
        try {
            const response = await fetch(endpoint, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ location }),
                signal: controller.signal
            });
            const payload = await response.json().catch(() => ({}));
            return response.ok ? payload : { ok: false, error: payload.error || `Weather lookup failed (${response.status}).` };
        } catch (error) {
            return { ok: false, error: error?.name === 'AbortError' ? 'Weather.com did not respond in time.' : 'Weather.com could not be reached.' };
        } finally {
            window.clearTimeout(timeoutId);
        }
    }

    function formatWeatherResult(result) {
        const lines = [`## Current weather${result.location ? ` in ${result.location}` : ''}`];
        if (result.temperature) lines.push(`**Temperature:** ${result.temperature}`);
        if (result.condition) lines.push(`**Conditions:** ${result.condition}`);
        if (result.feels_like) lines.push(`**Feels like:** ${result.feels_like}`);
        if (result.humidity) lines.push(`**Humidity:** ${result.humidity}`);
        if (result.wind) lines.push(`**Wind:** ${result.wind}`);
        if (result.observed_at) lines.push(`**Updated:** ${result.observed_at}`);
        lines.push('', 'Source: [Weather.com](' + result.url + ')');
        return lines.join('\n');
    }

    function isLikelyFactualQuestion(input) {
        const cleaned = input.trim().toLowerCase();
        if (cleaned.length < 6) return false;
        if (/^(who|what|when|where|why|how|which|tell\s+me\s+about|explain\s+who|how\s+old|how\s+many|how\s+tall|how\s+far)\b/.test(cleaned)) {
            return true;
        }
        return cleaned.endsWith('?') && cleaned.split(/\s+/).length >= 3;
    }

    function isCodeGenerationRequest(text) {
        const value = String(text || '').trim();
        if (!value) return false;

        const explicitCodingIntent = /\b(write|generate|create|build|make|implement|code|program|programming|script|debug|fix|refactor|rewrite|convert|finish|complete|update|modify|test)\b/i.test(value);
        const technicalTarget = /\b(code|coding|program|script|function|class|debug|bug|error|stack trace|api|endpoint|website|web app|mobile app|application|bot|automation|extension|database|query|algorithm|python|javascript|typescript|html|css|java|swift|kotlin|c\+\+|c#|rust|golang|\bgo\b|sql|bash|powershell|php|ruby|lua|react|node\.?js|swiftui|xcode|json|yaml|regex)\b/i.test(value);
        const directCodingQuestion = /\b(can you code|generate code|write code|create code|help me code|coding assistant)\b/i.test(value);
        return directCodingQuestion || (explicitCodingIntent && technicalTarget);
    }

    function buildConversationPrompt(messages, ragContext = '', codeMode = false) {
        const isBPE = typeof window !== 'undefined' && window.KezloEngine?.isBPE;
        const maxHistoryChars = isBPE ? (codeMode ? 2200 : 1400) : (codeMode ? 700 : 420);
        const systemHeader = codeMode
            ? 'System: You are Kezlo, an expert programming assistant. Follow the requested language, framework, and project structure. Return complete, usable code in fenced Markdown blocks with the correct language label. Include necessary imports, setup, and error handling. Prefer secure defaults, avoid invented APIs, and explain how to run the result. When modifying a project, preserve its existing appearance and behavior unless asked otherwise. Do not claim code was tested unless it was actually executed. Make reasonable assumptions and state them briefly.\n'
            : 'System: You are Kezlo, a clear, accurate, and helpful AI assistant. Answer directly using facts and concise formatting.\n';

        let contextBlock = '';
        if (ragContext && ragContext.trim()) {
            const trimmedRag = ragContext.trim().slice(0, isBPE ? 900 : 350);
            contextBlock = `Reference Context:\n${trimmedRag}\n\n`;
        }

        const turns = [];
        let usedChars = 0;

        for (let i = messages.length - 1; i >= 0; i--) {
            const msg = messages[i];
            if (!msg || !msg.content) continue;
            const prefix = msg.role === 'user' ? 'User: ' : 'Kezlo: ';
            const suffix = msg.role === 'assistant' ? '\n<END>\n' : '\n';
            const turnText = `${prefix}${msg.content}${suffix}`;

            if (turns.length > 0 && usedChars + turnText.length > maxHistoryChars) {
                break;
            }
            turns.unshift(turnText);
            usedChars += turnText.length;
        }

        return `${systemHeader}${contextBlock}${turns.join('')}Kezlo:`;
    }

    function createUuidV4() {
        if (window.crypto && typeof window.crypto.randomUUID === 'function') {
            return window.crypto.randomUUID();
        }
        if (!window.crypto || typeof window.crypto.getRandomValues !== 'function') {
            throw new Error('Secure UUID generation is unavailable in this browser.');
        }
        const bytes = new Uint8Array(16);
        window.crypto.getRandomValues(bytes);
        bytes[6] = (bytes[6] & 0x0f) | 0x40;
        bytes[8] = (bytes[8] & 0x3f) | 0x80;
        const hex = Array.from(bytes, (value) => value.toString(16).padStart(2, '0')).join('');
        return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
    }

    function getKezloWorkspaceId() {
        const key = 'kezlo_tools_workspace_id';
        try {
            let current = sessionStorage.getItem(key);
            if (!current || !/^[a-f0-9-]{36}$/i.test(current)) {
                current = createUuidV4();
                sessionStorage.setItem(key, current);
            }
            return current;
        } catch (_) {
            return createUuidV4();
        }
    }

    async function listSupabaseWorkspaceFiles() {
        const client = getSupabaseClient();
        const userId = supabaseSession?.user?.id || currentUser?.id;
        if (!client || !userId || !isAuthenticated()) {
            throw new Error('Sign in to access your private cloud workspace.');
        }
        const basePath = `${userId}/${getKezloWorkspaceId()}`;
        const bucket = client.storage.from('kezlo-workspaces');
        const files = [];
        const visit = async (folderPath) => {
            const { data, error } = await bucket.list(folderPath, {
                limit: 100,
                sortBy: { column: 'name', order: 'asc' }
            });
            if (error) throw error;
            for (const entry of data || []) {
                const objectPath = `${folderPath}/${entry.name}`;
                if (entry.id === null && !entry.metadata) {
                    await visit(objectPath);
                } else {
                    files.push({
                        path: objectPath.slice(basePath.length + 1),
                        bytes: Number(entry.metadata?.size || 0)
                    });
                }
            }
        };
        await visit(basePath);
        return { files, file_count: files.length };
    }

    async function saveWorkspaceFilesToSupabase(files) {
        const client = getSupabaseClient();
        const userId = supabaseSession?.user?.id || currentUser?.id;
        if (!client || !userId || !isAuthenticated()) {
            throw new Error('Sign in to save files to your private cloud workspace.');
        }
        if (!Array.isArray(files) || !files.length || files.length > 50) {
            throw new Error('Provide between 1 and 50 project files.');
        }
        const basePath = `${userId}/${getKezloWorkspaceId()}`;
        const bucket = client.storage.from('kezlo-workspaces');
        const seen = new Set();
        let totalBytes = 0;
        const prepared = files.map((item) => {
            const filePath = String(item?.path || '').replaceAll('\\', '/').trim();
            const parts = filePath.split('/');
            const content = item?.content;
            if (!filePath || filePath.length > 180 || filePath.startsWith('/') || parts.some((part) => !part || part === '.' || part === '..' || part.startsWith('.') || !/^[A-Za-z0-9_.-]+$/.test(part))) {
                throw new Error('Use a safe relative filename inside the cloud workspace.');
            }
            if (seen.has(filePath)) throw new Error(`Duplicate project file path: ${filePath}.`);
            if (typeof content !== 'string') throw new Error(`File content for ${filePath} must be text.`);
            const bytes = new TextEncoder().encode(content).length;
            if (bytes > 100 * 1024) throw new Error(`${filePath} exceeds the 100 KB per-file limit.`);
            totalBytes += bytes;
            seen.add(filePath);
            return { path: filePath, content, bytes };
        });
        if (totalBytes > 2 * 1024 * 1024) throw new Error('The combined cloud workspace files exceed 2 MB.');
        const current = await listSupabaseWorkspaceFiles();
        const existing = new Map(current.files.map((file) => [file.path, file.bytes]));
        const resultingCount = new Set([...existing.keys(), ...prepared.map((file) => file.path)]).size;
        if (resultingCount > 50) throw new Error('A cloud workspace can contain at most 50 files.');
        let resultingBytes = current.files.reduce((sum, file) => sum + file.bytes, 0);
        for (const file of prepared) resultingBytes += file.bytes - (existing.get(file.path) || 0);
        if (resultingBytes > 2 * 1024 * 1024) throw new Error('The total cloud workspace size cannot exceed 2 MB.');

        const created = [];
        for (const file of prepared) {
            const objectPath = `${basePath}/${file.path}`;
            const { error } = await bucket.upload(
                objectPath,
                new Blob([file.content], { type: 'text/plain; charset=utf-8' }),
                { upsert: true, contentType: 'text/plain; charset=utf-8' }
            );
            if (error) throw error;
            created.push({ path: file.path, bytes: file.bytes });
        }
        return {
            ok: true,
            storage: 'supabase',
            created_files: created,
            file_count: created.length,
            note: 'Files were saved to this account’s private Supabase workspace.'
        };
    }

    function classifyKezloToolIntent(text) {
        const value = String(text || '').trim();
        const fenced = value.match(/```([a-zA-Z0-9_+#.-]*)\s*\n([\s\S]*?)```/);
        const asksToRun = /\b(?:run|execute|test|compile)\s+(?:this|it|the\s+(?:code|program|script|file|snippet))\b|\b(?:run|execute|test|compile)\s+(?:my|the)\s+(?:code|program|script|file)\b/i.test(value);
        const asksToInspect = /\b(?:debug|fix|review|inspect|check|find\s+(?:the\s+)?(?:bug|error|issue)|why\s+(?:does|doesn't|isn't|is)\s+(?:this|the\s+code))\b/i.test(value);
        if (fenced && (asksToRun || asksToInspect)) {
            return {
                type: 'debug',
                language: (fenced[1] || 'text').toLowerCase(),
                code: fenced[2],
                run: asksToRun,
                filename: (value.match(/\bfilename\s*:\s*([A-Za-z0-9_.-]+)/i) || [])[1] || ''
            };
        }
        if (/\b(?:think through|think carefully about|make a plan|plan how to|create a plan|break down how to|break this into steps|map out how to|analyze how to|how would you approach)\b/i.test(value)) {
            return { type: 'think', task: value };
        }
        const asksOnlineImageText = /\b(?:find|search|look for|browse for)\b[\s\S]{0,140}\b(?:images?|pictures?|photos?|screenshots?)\b[\s\S]{0,160}\b(?:read|extract|recognize|transcribe)\b[\s\S]{0,100}\b(?:text|words|writing)\b/i.test(value)
            || /\b(?:read|extract|recognize|transcribe)\b[\s\S]{0,120}\b(?:text|words|writing)\b[\s\S]{0,100}\b(?:online|web|internet|images?|pictures?|photos?)\b/i.test(value);
        if (asksOnlineImageText) return { type: 'ocr-search', query: value };
        return null;
    }

    async function callKezloTools(path, payload) {
        if (path === '/kezloapi/v1/tools/files/create' && isAuthenticated()) {
            return saveWorkspaceFilesToSupabase(payload?.files || []);
        }
        const apiUrl = window.location.protocol === 'file:'
            ? `http://127.0.0.1:8000${path}`
            : path;
        const response = await fetch(apiUrl, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ...payload, workspace_id: getKezloWorkspaceId() })
        });
        let data = {};
        try { data = await response.json(); } catch (_) {}
        if (!response.ok) throw new Error(data.error || `Kezlo tools returned HTTP ${response.status}.`);
        return data;
    }

    async function handleKezloToolIntent(intent, onToken) {
        if (intent.type === 'think') {
            const result = await callKezloTools('/kezloapi/v1/tools/plan', { task: intent.task });
            const text = result.markdown || 'Kezlo could not create a task plan.';
            onToken(text);
            return { text, sources: [] };
        }
        if (intent.type === 'ocr-search') {
            const result = await callKezloTools('/kezloapi/v1/ocr/search', { query: intent.query });
            const lines = ['## Text found in online images', '', `Searched for: ${intent.query}`, ''];
            const matches = Array.isArray(result.results) ? result.results : [];
            if (!matches.length) lines.push('No readable image text was found in the public images returned by the search.');
            matches.forEach((item, index) => {
                lines.push(`### Image ${index + 1}: ${item.title || item.domain || 'Web image'}`);
                lines.push(`**Website:** ${item.domain || item.page_url || item.url || 'Unknown source'}`);
                if (item.ok && item.text) lines.push('```text\n' + String(item.text).slice(0, 9000) + '\n```');
                else lines.push(`OCR unavailable for this image: ${item.error || 'No text was recognized.'}`);
                lines.push('');
            });
            lines.push('Text recognition ran locally in Kezlo. Results may contain OCR mistakes.');
            const text = lines.join('\n');
            onToken(text);
            return { text, sources: Array.isArray(result.sources) ? result.sources : [] };
        }
        if (intent.type === 'debug') {
            const result = await callKezloTools('/kezloapi/v1/tools/debug', {
                code: intent.code,
                language: intent.language,
                filename: intent.filename
            });
            const lines = [
                `## Code review: ${result.filename}`,
                `**Language:** ${result.language}`,
                `**Result:** ${result.summary}`,
                `**Saved:** ${result.saved ? 'Yes, in this local workspace.' : 'No'}`
            ];
            if (Array.isArray(result.diagnostics) && result.diagnostics.length) {
                lines.push('', '### Diagnostics');
                result.diagnostics.forEach((item) => {
                    const location = item.line ? ` (line ${item.line}${item.column ? `, column ${item.column}` : ''})` : '';
                    lines.push(`- **${String(item.severity || 'info').toUpperCase()}**${location}: ${item.message}`);
                });
            }
            if (intent.run) {
                if (!result.ok) {
                    lines.push('', 'The code was not run because the available checks reported an error.');
                } else {
                    const preview = String(intent.code || '').slice(0, 500);
                    const hostname = String(window.location.hostname || '').toLowerCase();
                    const isLocalApp = window.location.protocol === 'file:' ||
                        hostname === 'localhost' || hostname === '127.0.0.1' || hostname === '::1';
                    const normalizedLanguage = String(intent.language || '').toLowerCase();
                    const browserLanguage = ['python', 'py', 'python3', 'javascript', 'js', 'mjs', 'cjs', 'node'].includes(normalizedLanguage);
                    const browserRunner = !isLocalApp && browserLanguage;
                    const confirmation = browserRunner
                        ? `Run this ${result.language} code in Kezlo's browser worker?\n\nFile: ${result.filename}\n\n${preview}${intent.code.length > 500 ? '\n…' : ''}\n\nThe worker is separate from the page and has no access to your device files or terminal. Common network APIs are blocked, but this is lightweight browser isolation, not a hardened security sandbox. Continue?`
                        : `Kezlo is asking permission to run this ${result.language} program on this computer.\n\nFile: ${result.filename}\n\n${preview}${intent.code.length > 500 ? '\n…' : ''}\n\nThe program will run with your account's normal permissions and may access local files or network resources. Only run code you understand and trust.\n\nRun it now?`;
                    if (browserRunner && !window.KezloCodeRunner) {
                        lines.push('', 'The browser code runner did not load. Refresh the page and try again.');
                    } else if (!isLocalApp && !browserRunner) {
                        lines.push('', `Hosted execution currently supports Python and JavaScript. The ${result.language} code was reviewed but not run.`);
                    } else if (window.confirm(confirmation)) {
                        try {
                            const execution = browserRunner
                                ? await window.KezloCodeRunner.run(intent.code, normalizedLanguage)
                                : await callKezloTools('/kezloapi/v1/tools/execute', {
                                    code: intent.code,
                                    language: intent.language,
                                    filename: result.filename
                                });
                            lines.push('', browserRunner ? '### Browser code run result' : '### Local run result');
                            lines.push(`**Runner:** ${browserRunner ? (normalizedLanguage === 'python' || normalizedLanguage === 'py' || normalizedLanguage === 'python3' ? 'Pyodide in a Web Worker' : 'JavaScript Web Worker') : 'Local runtime'}`);
                            lines.push(`**Exit code:** ${execution.exit_code === null ? 'Timed out' : execution.exit_code}`);
                            lines.push(`**Duration:** ${execution.duration_ms} ms`);
                            if (execution.stdout) lines.push('**Output**\n```text\n' + execution.stdout.trimEnd() + '\n```');
                            if (execution.stderr) lines.push('**Errors**\n```text\n' + execution.stderr.trimEnd() + '\n```');
                            if (execution.output_truncated) lines.push('Output was shortened to keep the conversation responsive.');
                        } catch (error) {
                            lines.push('', `**Could not run code:** ${error?.message || 'The runner is unavailable.'}`);
                        }
                    } else {
                        lines.push('', 'Execution cancelled. No program was started.');
                    }
                }
            }
            const text = lines.join('\n');
            onToken(text);
            return { text, sources: [] };
        }
        return null;
    }

    async function getKezloResponse(messages, onToken, options = {}) {
        const lastUserMsg = [...messages].reverse().find((m) => m.role === 'user')?.content || '';
        const toolIntent = classifyKezloToolIntent(lastUserMsg);
        if (toolIntent) {
            try {
                return await handleKezloToolIntent(toolIntent, onToken);
            } catch (error) {
                const message = `Kezlo tools: ${error?.message || 'The requested task could not be completed.'}`;
                onToken(message);
                return { text: message, sources: [] };
            }
        }
        const codeMode = isCodeGenerationRequest(lastUserMsg);
        const explicitSearch = Boolean(options.forceWebSearch) || webSearchEnabled;
        const cleanedQuery = lastUserMsg.trim();
        const internetUnavailable = internetConnection.state === 'offline' || navigator.onLine === false;

        if (isWeatherQuestion(cleanedQuery)) {
            const location = extractWeatherLocation(cleanedQuery);
            if (!location) {
                const message = 'Which city or ZIP code should I check on Weather.com?';
                onToken(message);
                return { text: message, sources: [] };
            }
            if (internetUnavailable) {
                const message = 'Weather.com needs an internet connection. Reconnect and ask again.';
                onToken(message);
                return { text: message, sources: [] };
            }
            onToken(`Checking Weather.com for ${location}...`);
            const weather = await searchWeather(location);
            if (weather?.ok) {
                const text = formatWeatherResult(weather);
                onToken(text);
                return { text, sources: weather.url ? [{ title: 'Weather.com', domain: 'weather.com', url: weather.url }] : [] };
            }
            const message = `I couldn't read current conditions from Weather.com for ${location}. ${weather?.error || 'The page may be blocking automated requests or loading its weather data with JavaScript.'}`;
            onToken(message);
            return { text: message, sources: weather?.url ? [{ title: 'Weather.com', domain: 'weather.com', url: weather.url }] : [] };
        }

        if (!explicitSearch) {
            const mathAnswer = trySolveMath(cleanedQuery);
            if (mathAnswer) {
                onToken(mathAnswer);
                return { text: mathAnswer, sources: [] };
            }

            const quickReply = matchQuickConversationalReply(cleanedQuery);
            if (quickReply) {
                onToken(quickReply);
                return { text: quickReply, sources: [] };
            }

            const dictAnswer = await tryDefineWord(cleanedQuery);
            if (dictAnswer) {
                onToken(dictAnswer);
                return { text: dictAnswer, sources: [] };
            }
        }

        const autoFactSearch = !explicitSearch && isLikelyFactualQuestion(cleanedQuery);
        let ragContext = '';
        let sources = [];

        if ((explicitSearch || autoFactSearch) && cleanedQuery && !internetUnavailable) {
            onToken(`Searching Google for "${cleanedQuery}"...`);
            const webRes = await searchWeb(cleanedQuery);
            if (webRes && webRes.content && !webRes.title?.startsWith('No Matching')) {
                ragContext = webRes.content.trim();
                sources = Array.isArray(webRes.sources) ? webRes.sources : [];

                if ((autoFactSearch || explicitSearch) && !codeMode) {
                    onToken(ragContext);
                    return { text: ragContext, sources };
                }
            }
        }

        const prompt = buildConversationPrompt(
            messages.map((m, i) =>
                i === messages.length - 1 && m.role === 'user'
                    ? { ...m, content: cleanedQuery || m.content }
                    : m
            ),
            ragContext,
            codeMode
        );

        const apiUrl = window.location.protocol === 'file:'
            ? 'http://127.0.0.1:8000/kezloapi/v1/completions'
            : '/kezloapi/v1/completions';

        activeAbortController = new AbortController();

        try {
            const res = await fetch(apiUrl, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                signal: activeAbortController.signal,
                body: JSON.stringify({
                    model: 'kezlo-2',
                    prompt,
                    stream: true,
                    code_mode: codeMode,
                    max_tokens: codeMode ? 1600 : 320,
                    temperature: codeMode ? 0.2 : 0.45,
                    top_k: codeMode ? 32 : 24,
                    top_p: 0.9,
                    stop: ['<END>', '<|endoftext|>', '\nUser:']
                })
            });

            if (!res.ok) {
                let errorMessage = `Kezlo could not generate a response (HTTP ${res.status}).`;
                try {
                    const errorPayload = await res.json();
                    if (errorPayload?.error) errorMessage = String(errorPayload.error);
                } catch (_) {}
                onToken(errorMessage);
                return { text: errorMessage, sources };
            }

            if (res.ok && res.body) {
                const reader = res.body.getReader();
                const decoder = new TextDecoder('utf-8');
                let buffer = '';
                let fullText = '';

                while (true) {
                    const { done, value } = await reader.read();
                    if (done) break;
                    buffer += decoder.decode(value, { stream: true });

                    const lines = buffer.split('\n');
                    buffer = lines.pop() || '';

                    for (const line of lines) {
                        const trimmed = line.trim();
                        if (!trimmed.startsWith('data:')) continue;
                        const payload = trimmed.slice(5).trim();
                        if (payload === '[DONE]') break;

                        try {
                            const parsed = JSON.parse(payload);
                            const delta = parsed?.choices?.[0]?.text || '';
                            if (delta) {
                                fullText += delta;
                                onToken(fullText);
                            }
                        } catch (_) {
                        }
                    }
                }

                if (fullText.trim()) {
                    return { text: fullText.trim(), sources };
                }
            }
        } catch (err) {
            if (err && err.name === 'AbortError') {
                return { text: '', sources: [] };
            }
        }

        if (ragContext) {
            onToken(ragContext);
            return { text: ragContext, sources };
        }

        const fallbackMsg = internetUnavailable
            ? "You're offline. Kezlo has paused web search, but local chat needs the Kezlo server to be running. Start it with `python server.py`, then try again."
            : "I'm ready to help! Make sure `server.py` is running and `data/brain.json` has been trained (`python train.py --stage auto`).";
        onToken(fallbackMsg);
        return { text: fallbackMsg, sources };
    }

    async function syncAvatarFromAccount() {
        const creds = getAuthCredentials();
        if (!creds) return;

        const { data, error } = await executeAccountRpc('get_user_avatar', creds);
        if (!error && data) {
            localStorage.setItem(STORAGE_KEYS.USER_AVATAR, data);
            applyAvatarToUI(data);
        }
    }

    async function saveAvatarToAccount(dataUrl) {
        if (!isAuthenticated()) return;
        localStorage.setItem(STORAGE_KEYS.USER_AVATAR, dataUrl);
        applyAvatarToUI(dataUrl);

        const creds = getAuthCredentials();
        if (!creds) return;

        const { error } = await executeAccountRpc('update_user_avatar', {
            ...creds,
            p_avatar_url: dataUrl
        });
        if (error) showNetworkToast(`Profile picture was not synced: ${error.message}`);
    }

    function applyAvatarToUI(avatarUrl) {
        const imgEls = document.querySelectorAll('#sidebarAvatarImg, #profileAvatarImg, .sidebar-avatar-img');
        const fallbackEls = document.querySelectorAll('#sidebarAvatarFallback, #profileAvatarFallback, .sidebar-avatar-fallback');

        imgEls.forEach((imgEl) => {
            if (avatarUrl) {
                imgEl.src = avatarUrl;
                imgEl.hidden = false;
                imgEl.style.display = 'block';
            } else {
                imgEl.removeAttribute('src');
                imgEl.hidden = true;
                imgEl.style.display = 'none';
            }
        });

        fallbackEls.forEach((fallbackEl) => {
            fallbackEl.hidden = Boolean(avatarUrl);
            fallbackEl.style.display = avatarUrl ? 'none' : 'flex';
        });
    }

    async function syncSessionsFromAccount() {
        if (!isAuthenticated()) {
            sessions = [];
            activeSessionId = null;
            clearGuestStorage();
            renderSessionList();
            renderActiveConversation();
            return;
        }

        const creds = getAuthCredentials();
        if (!creds) {
            sessions = [];
            renderSessionList();
            renderActiveConversation();
            return;
        }

        const { data, error } = await executeAccountRpc('get_user_sessions', creds);
        if (error) {
            sessions = [];
            renderSessionList();
            renderActiveConversation();
            showNetworkToast('Could not load your Supabase chat history. Check your connection and try again.');
            return;
        }

        if (Array.isArray(data)) {
            sessions = data.map((row) => ({
                id: row.id,
                title: row.title || 'Untitled chat',
                messages: Array.isArray(row.messages) ? row.messages : [],
                updatedAt: row.updated_at || new Date().toISOString()
            }));
            saveLocalJSON(STORAGE_KEYS.LOCAL_SESSIONS, sessions);
            if (!activeSessionId && sessions.length > 0) {
                activeSessionId = sessions[0].id;
                localStorage.setItem(STORAGE_KEYS.ACTIVE_SESSION_ID, activeSessionId);
            }
            renderSessionList();
            renderActiveConversation();
        }
    }

    async function persistSession(session) {
        const idx = sessions.findIndex((s) => s.id === session.id);
        if (idx >= 0) {
            sessions[idx] = session;
        } else {
            sessions.unshift(session);
        }

        if (!isAuthenticated()) {
            clearGuestStorage();
            renderSessionList();
            return;
        }

        saveLocalJSON(STORAGE_KEYS.LOCAL_SESSIONS, sessions);
        renderSessionList();

        const creds = getAuthCredentials();
        if (!creds) return;

        const { error } = await executeAccountRpc('upsert_user_session', {
            ...creds,
            p_id: session.id,
            p_title: session.title,
            p_messages: session.messages
        });
        if (error) showNetworkToast(`This conversation was not synced to Supabase: ${error.message}`);
    }

    async function deleteSessionFromStorage(sessionId) {
        sessions = sessions.filter((s) => s.id !== sessionId);

        if (activeSessionId === sessionId) {
            activeSessionId = sessions[0]?.id || null;
            if (isAuthenticated()) {
                localStorage.setItem(STORAGE_KEYS.ACTIVE_SESSION_ID, activeSessionId || '');
            }
            renderActiveConversation();
        }
        renderSessionList();

        if (!isAuthenticated()) {
            clearGuestStorage();
            return;
        }

        saveLocalJSON(STORAGE_KEYS.LOCAL_SESSIONS, sessions);

        const creds = getAuthCredentials();
        if (!creds) return;

        const { error } = await executeAccountRpc('delete_user_session', {
            ...creds,
            p_id: sessionId
        });
        if (error) showNetworkToast(`The conversation was not deleted from Supabase: ${error.message}`);
    }

    async function clearAllSessions() {
        const toDelete = [...sessions];
        sessions = [];
        activeSessionId = null;
        clearGuestStorage();
        renderSessionList();
        renderActiveConversation();

        if (!isAuthenticated()) return;

        const creds = getAuthCredentials();
        if (!creds) return;

        await Promise.all(
            toDelete.map((s) =>
                executeAccountRpc('delete_user_session', {
                    ...creds,
                    p_id: s.id
                })
            )
        );
    }

    function getInternalSupabaseEmail(username) {
        const encoded = window.btoa(String(username).trim().toLowerCase())
            .replace(/=/g, '')
            .replace(/\+/g, '-')
            .replace(/\//g, '_');
        return `kezlo-${encoded}@users.kezlo.invalid`;
    }

    async function handleAuthSubmit(mode, username, password) {
        const client = getSupabaseClient();
        if (!client) throw new Error(getSupabaseSetupMessage());

        const cleanUsername = String(username || '').trim();
        if (!/^[a-zA-Z0-9_.-]{3,24}$/.test(cleanUsername)) {
            throw new Error('Username must be 3–24 characters and use only letters, numbers, _, ., or -.');
        }
        if (mode === 'signup' && isReservedUsername(cleanUsername)) {
            throw new Error('That username is reserved and cannot be registered.');
        }
        if (String(password || '').length < 8) {
            throw new Error('Password must be at least 8 characters.');
        }

        const email = getInternalSupabaseEmail(cleanUsername);
        let result;
        if (mode === 'signup') {
            result = await client.auth.signUp({
                email,
                password,
                options: { data: { username: cleanUsername } }
            });
        } else {
            result = await client.auth.signInWithPassword({ email, password });
        }

        if (result.error) {
            const raw = result.error.message || 'Authentication failed.';
            if (/already registered|already been registered|user already exists/i.test(raw)) {
                throw new Error('That username is already taken. Try logging in instead.');
            }
            if (mode === 'signup' && /database error saving new user/i.test(raw)) {
                throw new Error('This username may already be taken, or the Kezlo Supabase SQL setup has not been applied yet.');
            }
            if (/invalid login credentials/i.test(raw)) {
                throw new Error('Invalid username or password.');
            }
            throw new Error(raw);
        }

        const session = result.data?.session;
        if (!session) {
            throw new Error('Username-only signup needs email confirmation turned OFF in Supabase Authentication settings. No email address is collected or sent by Kezlo.');
        }

        await hydrateSupabaseSession(session);
    }

    async function logoutUser() {
        const client = getSupabaseClient();
        supabaseSession = null;
        currentUser = null;
        sessions = [];
        activeSessionId = null;
        localStorage.removeItem(STORAGE_KEYS.USER_AVATAR);
        clearGuestStorage();
        applyAvatarToUI(null);
        updateAccountUI();
        renderSessionList();
        renderActiveConversation();
        if (client) {
            try {
                await client.auth.signOut();
            } catch {}
        }
    }

    function updateAccountUI() {
        const signedIn = isAuthenticated();
        document.documentElement.classList.toggle('has-auth-session', signedIn);

        const nameEls = document.querySelectorAll('#sidebarProfileName, #profileUsername, .sidebar-profile-name');
        const fallbackEls = document.querySelectorAll('#sidebarAvatarFallback, #profileAvatarFallback, .sidebar-avatar-fallback');
        const badgeEl = document.getElementById('userEmailBadge');
        const authLoggedOut = document.getElementById('authLoggedOut');
        const authLoggedIn = document.getElementById('authLoggedIn');
        const profileActionBtn = document.getElementById('profileAuthActionBtn');
        const changeAvatarBtn = document.getElementById('changeAvatarBtn');

        if (signedIn) {
            nameEls.forEach((el) => {
                el.textContent = currentUser.username;
            });
            fallbackEls.forEach((el) => {
                el.textContent = currentUser.username[0].toUpperCase();
            });
            if (badgeEl) badgeEl.textContent = currentUser.username;
            if (authLoggedOut) {
                authLoggedOut.hidden = true;
                authLoggedOut.style.display = 'none';
            }
            if (authLoggedIn) {
                authLoggedIn.hidden = false;
                authLoggedIn.style.display = 'flex';
            }
            if (profileActionBtn) {
                profileActionBtn.hidden = false;
                profileActionBtn.style.display = 'inline-flex';
                profileActionBtn.textContent = 'Log out';
            }
            const settingsAccountDescription = document.getElementById('settingsAccountDescription');
            if (settingsAccountDescription) settingsAccountDescription.textContent = `Signed in as ${currentUser.username}. Your Kezlo account is synced with Supabase.`;
            if (changeAvatarBtn) {
                changeAvatarBtn.hidden = false;
                changeAvatarBtn.disabled = false;
                changeAvatarBtn.style.display = 'block';
            }
        } else {
            nameEls.forEach((el) => {
                el.textContent = 'Guest';
            });
            fallbackEls.forEach((el) => {
                el.textContent = 'G';
            });
            if (badgeEl) badgeEl.textContent = '';
            if (authLoggedOut) {
                authLoggedOut.hidden = false;
                authLoggedOut.style.display = 'flex';
            }
            if (authLoggedIn) {
                authLoggedIn.hidden = true;
                authLoggedIn.style.display = 'none';
            }
            if (profileActionBtn) {
                profileActionBtn.hidden = false;
                profileActionBtn.style.display = 'inline-flex';
                profileActionBtn.textContent = 'Log in';
            }
            const settingsAccountDescription = document.getElementById('settingsAccountDescription');
            if (settingsAccountDescription) settingsAccountDescription.textContent = 'You are using Kezlo as a guest. Sign in with a username and password to sync your account with Supabase.';
            if (changeAvatarBtn) {
                changeAvatarBtn.hidden = true;
                changeAvatarBtn.style.display = 'none';
            }
        }
    }

    function openAuthModal(mode = 'login') {
        authModalMode = mode;
        const backdrop = document.getElementById('authModalBackdrop');
        if (!backdrop) return;

        const titleEl = document.getElementById('authModalTitle');
        const subtitleEl = document.getElementById('authModalSubtitle');
        const submitBtn = document.getElementById('authSubmitBtn');
        const switchPrompt = document.getElementById('authSwitchPrompt');
        const switchBtn = document.getElementById('authSwitchBtn');
        const feedbackEl = document.getElementById('authFeedback');
        const userInput = document.getElementById('authUsername');
        const passInput = document.getElementById('authPassword');

        if (titleEl) titleEl.textContent = mode === 'login' ? 'Welcome Back' : 'Create Account';
        if (subtitleEl) {
            subtitleEl.textContent = mode === 'login'
                ? 'Log in with your username and password'
                : 'Create an account with a username and password. No email required.';
        }
        if (submitBtn) submitBtn.textContent = mode === 'login' ? 'Log in' : 'Sign up';
        if (switchPrompt) {
            switchPrompt.textContent = mode === 'login' ? "Don't have an account? " : 'Already have an account? ';
        }
        if (switchBtn) switchBtn.textContent = mode === 'login' ? 'Sign up' : 'Log in';
        if (feedbackEl) {
            feedbackEl.textContent = '';
            feedbackEl.hidden = true;
            feedbackEl.classList.remove('success');
        }
        if (passInput) {
            passInput.value = '';
            passInput.type = 'password';
            passInput.autocomplete = mode === 'signup' ? 'new-password' : 'current-password';
        }

        backdrop.removeAttribute('inert');
        backdrop.setAttribute('aria-hidden', 'false');
        backdrop.classList.add('open');

        if (userInput) {
            setTimeout(() => userInput.focus(), 40);
        }
    }

    function closeAuthModal() {
        const backdrop = document.getElementById('authModalBackdrop');
        if (!backdrop) return;
        backdrop.classList.remove('open');
        backdrop.setAttribute('aria-hidden', 'true');
        backdrop.setAttribute('inert', '');
        if (document.activeElement instanceof HTMLElement) {
            document.activeElement.blur();
        }
    }

    function openConfirmModal() {
        const backdrop = document.getElementById('confirmModalBackdrop');
        if (!backdrop) return;
        backdrop.removeAttribute('inert');
        backdrop.setAttribute('aria-hidden', 'false');
        backdrop.classList.add('open');
    }

    function closeConfirmModal() {
        const backdrop = document.getElementById('confirmModalBackdrop');
        if (!backdrop) return;
        backdrop.classList.remove('open');
        backdrop.setAttribute('aria-hidden', 'true');
        backdrop.setAttribute('inert', '');
        if (document.activeElement instanceof HTMLElement) {
            document.activeElement.blur();
        }
    }

    function setPopoverOpen(popoverEl, open) {
        if (!popoverEl) return;
        popoverEl.hidden = !open;
        popoverEl.classList.toggle('open', open);
    }

    function updateSendButtonState() {
        const sendBtn = document.getElementById('sendBtn');
        const inputEl = document.getElementById('promptInput');
        if (!sendBtn) return;

        if (isGenerating) {
            sendBtn.disabled = false;
            sendBtn.classList.add('stop-mode');
        } else {
            sendBtn.classList.remove('stop-mode');
            const hasText = Boolean(inputEl && inputEl.value.trim().length > 0);
            sendBtn.disabled = !hasText && !pendingChatImageDataUrl;
        }
    }

    function escapeHTML(str) {
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function formatMessageMarkdown(text) {
        let html = escapeHTML(text);
        html = html.replace(/```([a-zA-Z0-9_+#.-]*)\n?([\s\S]*?)```/g, (_, lang, code) => {
            const language = /^[a-zA-Z0-9_+#.-]{0,30}$/.test(lang) ? lang : '';
            const langLabel = language ? `<span class="code-lang">${language}</span>` : '<span class="code-lang">code</span>';
            return `<div class="code-block"><div class="code-header">${langLabel}<div class="code-actions"><button type="button" class="save-code-file-btn" title="Save this code in the Kezlo workspace">Save file</button><button type="button" class="download-code-btn" title="Download file to your device" aria-label="Download file">${DOWNLOAD_ICON_SVG}</button><button type="button" class="copy-code-btn" title="Copy code" aria-label="Copy code">${COPY_ICON_SVG}</button></div></div><pre><code>${code}</code></pre></div>`;
        });
        html = html.replace(/`([^`]+)`/g, '<code>$1</code>');
        html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
        html = html.replace(/\*([^*]+)\*/g, '<em>$1</em>');
        return html;
    }

    function copyTextWithFeedback(text, btnEl) {
        if (!navigator.clipboard) return;
        navigator.clipboard.writeText(text).then(() => {
            if (!btnEl) return;
            const prev = btnEl.innerHTML;
            btnEl.innerHTML = CHECK_ICON_SVG;
            btnEl.classList.add('copied');
            setTimeout(() => {
                btnEl.innerHTML = prev;
                btnEl.classList.remove('copied');
            }, 1400);
        }).catch(() => { });
    }

    function getActiveSession() {
        return sessions.find((s) => s.id === activeSessionId) || null;
    }

    function createNewSession(initialTitle = 'New Chat') {
        const newSession = {
            id: createUuidV4(),
            title: initialTitle,
            messages: [],
            updatedAt: new Date().toISOString()
        };
        activeSessionId = newSession.id;
        sessions.unshift(newSession);

        if (isAuthenticated()) {
            localStorage.setItem(STORAGE_KEYS.ACTIVE_SESSION_ID, activeSessionId);
            saveLocalJSON(STORAGE_KEYS.LOCAL_SESSIONS, sessions);
        } else {
            clearGuestStorage();
        }

        renderSessionList();
        renderActiveConversation();
        return newSession;
    }

    function renderSessionList() {
        const listEl = document.getElementById('historyList') || document.getElementById('chatHistoryList');
        if (!listEl) return;

        listEl.innerHTML = '';
        if (sessions.length === 0) {
            const empty = document.createElement('div');
            empty.className = 'history-empty';
            empty.textContent = isAuthenticated() ? 'No saved chats yet.' : 'Guest chats are temporary.';
            listEl.appendChild(empty);
            return;
        }

        for (const sess of sessions) {
            const item = document.createElement('div');
            item.className = `history-item${sess.id === activeSessionId ? ' active' : ''}`;

            const titleSpan = document.createElement('span');
            titleSpan.className = 'history-title';
            titleSpan.textContent = sess.title || 'New Chat';
            titleSpan.addEventListener('click', () => {
                activeSessionId = sess.id;
                if (isAuthenticated()) {
                    localStorage.setItem(STORAGE_KEYS.ACTIVE_SESSION_ID, activeSessionId);
                }
                document.body.classList.remove('sidebar-open');
                renderSessionList();
                renderActiveConversation();
            });

            const delBtn = document.createElement('button');
            delBtn.type = 'button';
            delBtn.className = 'delete-chat-btn';
            delBtn.title = 'Delete chat';
            delBtn.textContent = '×';
            delBtn.addEventListener('click', (e) => {
                e.stopPropagation();
                deleteSessionFromStorage(sess.id);
            });

            item.appendChild(titleSpan);
            item.appendChild(delBtn);
            listEl.appendChild(item);
        }
    }

    function getChatContainer() {
        return document.getElementById('chatArea');
    }

    function renderActiveConversation() {
        const container = getChatContainer();
        if (!container) return;

        const session = getActiveSession();
        container.innerHTML = '';

        if (!session || session.messages.length === 0) {
            return;
        }

        session.messages.forEach((msg, index) => {
            appendMessageBubble(msg.role, msg.content, msg.sources || [], index);
        });
        container.scrollTop = container.scrollHeight;
    }

    function openInlineEditor(bubbleEl, actionsEl, msgIndex, originalText) {
        const container = getChatContainer();
        if (!container || !bubbleEl) return;

        bubbleEl.style.display = 'none';
        if (actionsEl) actionsEl.style.display = 'none';

        const editor = document.createElement('div');
        editor.className = 'inline-edit-box';

        const textarea = document.createElement('textarea');
        textarea.className = 'inline-edit-textarea';
        textarea.value = originalText;

        const controls = document.createElement('div');
        controls.className = 'inline-edit-controls';

        const cancelBtn = document.createElement('button');
        cancelBtn.type = 'button';
        cancelBtn.className = 'inline-edit-btn cancel';
        cancelBtn.textContent = 'Cancel';
        cancelBtn.addEventListener('click', () => {
            editor.remove();
            bubbleEl.style.display = '';
            if (actionsEl) actionsEl.style.display = '';
        });

        const saveBtn = document.createElement('button');
        saveBtn.type = 'button';
        saveBtn.className = 'inline-edit-btn save';
        saveBtn.textContent = 'Send';
        saveBtn.addEventListener('click', async () => {
            const updated = textarea.value.trim();
            if (!updated || isGenerating) return;
            const session = getActiveSession();
            if (!session) return;

            session.messages = session.messages.slice(0, msgIndex);
            session.messages.push({ role: 'user', content: updated });
            if (msgIndex === 0) {
                session.title = updated.slice(0, 42);
            }
            session.updatedAt = new Date().toISOString();
            renderActiveConversation();
            await runAssistantTurn(session);
        });

        controls.appendChild(cancelBtn);
        controls.appendChild(saveBtn);
        editor.appendChild(textarea);
        editor.appendChild(controls);
        container.insertBefore(editor, bubbleEl);
        textarea.focus();
    }

    function renderSearchStatus(bubble, label) {
        if (!bubble) return;
        bubble.classList.add('searching-status');
        bubble.replaceChildren();

        const icon = document.createElement('span');
        icon.className = 'search-status-icon';
        icon.innerHTML = GLOBE_ICON_SVG;

        const text = document.createElement('span');
        text.className = 'search-status-text';
        text.textContent = label;

        bubble.appendChild(icon);
        bubble.appendChild(text);
    }

    function getSourceFaviconUrl(source) {
        if (typeof source?.favicon_url === 'string' && /^https?:\/\//i.test(source.favicon_url)) {
            return source.favicon_url;
        }
        try {
            const host = new URL(source?.url || '').hostname;
            if (host) return `https://${host}/favicon.ico`;
        } catch (_) {}
        return '';
    }

    function appendMessageBubble(role, content, sources = [], msgIndex = null) {
        const container = getChatContainer();
        if (!container) return null;

        const bubbleClass = role === 'assistant' ? 'kezlo' : 'user';
        const bubble = document.createElement('div');
        bubble.className = `message ${bubbleClass}`;
        bubble.innerHTML = formatMessageMarkdown(content);
        container.appendChild(bubble);

        if (role === 'assistant' && Array.isArray(sources) && sources.length > 0) {
            const chipsDiv = document.createElement('div');
            chipsDiv.className = 'message-sources';
            const label = document.createElement('span');
            label.className = 'sources-label';
            label.textContent = 'Sources';
            chipsDiv.appendChild(label);

            for (const src of sources.slice(0, 6)) {
                if (!src?.url) continue;
                const a = document.createElement('a');
                a.className = 'source-chip';
                a.href = src.url;
                a.target = '_blank';
                a.rel = 'noopener noreferrer';
                a.title = src.title || src.domain || 'Open source website';

                const faviconUrl = getSourceFaviconUrl(src);
                if (faviconUrl) {
                    const favicon = document.createElement('img');
                    favicon.className = 'source-favicon';
                    favicon.alt = '';
                    favicon.loading = 'lazy';
                    favicon.decoding = 'async';
                    favicon.referrerPolicy = 'no-referrer';
                    favicon.src = faviconUrl;
                    favicon.addEventListener('error', () => {
                        const fallbackUrl = (() => {
                            try {
                                const host = new URL(src.url).hostname;
                                return `https://${host}/favicon.ico`;
                            } catch (_) { return ''; }
                        })();
                        if (fallbackUrl && favicon.src !== fallbackUrl && !favicon.dataset.fallbackTried) {
                            favicon.dataset.fallbackTried = '1';
                            favicon.src = fallbackUrl;
                        } else {
                            favicon.remove();
                        }
                    }, { once: false });
                    a.appendChild(favicon);
                }

                const domSpan = document.createElement('span');
                domSpan.className = 'source-domain';
                domSpan.textContent = src.domain || src.title || 'Source';
                a.appendChild(domSpan);
                chipsDiv.appendChild(a);
            }
            if (chipsDiv.children.length > 1) {
                container.appendChild(chipsDiv);
            }
        }

        const actions = document.createElement('div');
        actions.className = `message-actions ${bubbleClass}-actions`;

        const copyBtn = document.createElement('button');
        copyBtn.type = 'button';
        copyBtn.className = 'message-action-btn copy-message-btn';
        copyBtn.title = 'Copy';
        copyBtn.setAttribute('aria-label', 'Copy');
        copyBtn.innerHTML = COPY_ICON_SVG;
        copyBtn.addEventListener('click', () => copyTextWithFeedback(bubble.textContent || content, copyBtn));
        actions.appendChild(copyBtn);

        if (role === 'user' && typeof msgIndex === 'number') {
            const editBtn = document.createElement('button');
            editBtn.type = 'button';
            editBtn.className = 'message-action-btn edit-message-btn';
            editBtn.title = 'Edit prompt';
            editBtn.setAttribute('aria-label', 'Edit prompt');
            editBtn.innerHTML = EDIT_ICON_SVG;
            editBtn.addEventListener('click', () => {
                if (!isGenerating) {
                    openInlineEditor(bubble, actions, msgIndex, content);
                }
            });
            actions.appendChild(editBtn);
        }

        if (role === 'assistant' && typeof msgIndex === 'number') {
            const regenBtn = document.createElement('button');
            regenBtn.type = 'button';
            regenBtn.className = 'message-action-btn regenerate-message-btn';
            regenBtn.title = 'Regenerate response';
            regenBtn.setAttribute('aria-label', 'Regenerate response');
            regenBtn.innerHTML = REGEN_ICON_SVG;
            regenBtn.addEventListener('click', async () => {
                if (isGenerating) return;
                const session = getActiveSession();
                if (!session) return;
                session.messages = session.messages.slice(0, msgIndex);
                session.updatedAt = new Date().toISOString();
                renderActiveConversation();
                await runAssistantTurn(session);
            });
            actions.appendChild(regenBtn);
        }

        container.appendChild(actions);
        container.scrollTop = container.scrollHeight;
        return bubble;
    }

    function appendWorksheetPreviews(previews) {
        const container = getChatContainer();
        if (!container || !Array.isArray(previews) || !previews.length) return;
        const section = document.createElement('section');
        section.className = 'worksheet-preview-strip';
        const heading = document.createElement('div');
        heading.className = 'worksheet-preview-heading';
        heading.textContent = 'Completed worksheet, image enhancements, and zoomed regions';
        section.appendChild(heading);
        const grid = document.createElement('div');
        grid.className = 'worksheet-preview-grid';
        previews.slice(0, 10).forEach((item) => {
            if (!item || typeof item.data_url !== 'string' || !item.data_url.startsWith('data:image/')) return;
            const card = document.createElement('a');
            card.className = 'worksheet-preview-card';
            card.href = item.data_url;
            card.target = '_blank';
            card.rel = 'noopener noreferrer';
            card.title = 'Open this enhanced crop at full size';
            const image = document.createElement('img');
            image.src = item.data_url;
            image.alt = String(item.label || 'Enhanced worksheet crop').slice(0, 100);
            image.loading = 'lazy';
            image.decoding = 'async';
            const label = document.createElement('span');
            label.textContent = String(item.label || 'Preview').slice(0, 100);
            card.append(image, label);
            grid.appendChild(card);
        });
        if (!grid.children.length) return;
        section.appendChild(grid);
        container.appendChild(section);
        container.scrollTop = container.scrollHeight;
    }

    async function runAssistantTurn(session) {
        const container = getChatContainer();
        const assistantBubble = appendMessageBubble('assistant', '...');
        const searchStages = [
            'Searching Google...',
            'Opening websites from the results...',
            'Reading the source pages...',
            'Gathering useful details...',
            'Finishing the search...'
        ];
        let searchStageIndex = 0;
        let searchProgressTimer = null;

        function stopSearchProgress() {
            if (searchProgressTimer) {
                clearInterval(searchProgressTimer);
                searchProgressTimer = null;
            }
        }

        isGenerating = true;
        updateSendButtonState();

        try {
            const result = await getKezloResponse(
                session.messages,
                (partialText) => {
                    if (!assistantBubble) return;
                    if (typeof partialText === 'string' && /^Searching Google for /i.test(partialText)) {
                        if (!searchProgressTimer) {
                            searchStageIndex = 0;
                            renderSearchStatus(assistantBubble, searchStages[searchStageIndex]);
                            searchProgressTimer = setInterval(() => {
                                searchStageIndex = (searchStageIndex + 1) % searchStages.length;
                                renderSearchStatus(assistantBubble, searchStages[searchStageIndex]);
                                if (container) container.scrollTop = container.scrollHeight;
                            }, 1150);
                        }
                    } else {
                        stopSearchProgress();
                        assistantBubble.classList.remove('searching-status');
                        assistantBubble.innerHTML = formatMessageMarkdown(partialText);
                    }
                    if (container) container.scrollTop = container.scrollHeight;
                },
                { forceWebSearch: webSearchEnabled }
            );

            const finalReply = result?.text || '';
            const sources = result?.sources || [];

            if (finalReply) {
                session.messages.push({
                    role: 'assistant',
                    content: finalReply,
                    sources
                });
                session.updatedAt = new Date().toISOString();
                renderActiveConversation();
                await persistSession(session);
            }
        } finally {
            stopSearchProgress();
            if (assistantBubble) assistantBubble.classList.remove('searching-status');
            isGenerating = false;
            activeAbortController = null;
            updateSendButtonState();
        }
    }

    async function handleSendPrompt() {
        const inputEl = document.getElementById('promptInput');
        if (!inputEl) return;

        if (isGenerating && activeAbortController) {
            activeAbortController.abort();
            isGenerating = false;
            updateSendButtonState();
            return;
        }

        const promptText = inputEl.value.trim();
        const imageDataUrl = pendingChatImageDataUrl;
        const imageName = pendingChatImageName;
        if (!promptText && !imageDataUrl) return;

        inputEl.value = '';
        inputEl.style.height = 'auto';
        pendingChatImageDataUrl = '';
        pendingChatImageName = '';
        const preview = document.getElementById('chatImagePreview');
        if (preview) { preview.hidden = true; preview.innerHTML = ''; }
        updateSendButtonState();

        let messageContent = promptText || 'Please read the text in this image.';
        if (imageDataUrl) {
            let worksheetResult = null;
            showNetworkToast('Enhancing the image, zooming into regions, and analyzing worksheet questions locally...');
            try {
                worksheetResult = await callKezloTools('/kezloapi/v1/worksheet/analyze', {
                    image_data_url: imageDataUrl,
                    filename: imageName,
                    use_web_search: Boolean(webSearchEnabled)
                });
            } catch (worksheetError) {
                try {
                    const imageResult = await callKezloTools('/kezloapi/v1/ocr', {
                        image_data_url: imageDataUrl,
                        filename: imageName
                    });
                    if (imageResult.ok && imageResult.text) {
                        messageContent += `\n\n[Image attachment: ${imageName}]\n\nText recognized locally from the image (review for OCR errors):\n${String(imageResult.text).slice(0, 16000)}`;
                    } else {
                        messageContent += `\n\n[Image attachment: ${imageName}]\n\nKezlo could not recognize readable text. ${imageResult.note || 'Try a sharper, straight-on image.'}`;
                    }
                } catch (error) {
                    messageContent += `\n\n[Image attachment: ${imageName}]\n\nLocal image analysis could not run: ${error?.message || worksheetError?.message || 'Install the local vision and worksheet dependencies.'}`;
                }
            }

            if (worksheetResult) {
                let worksheetSession = getActiveSession();
                const titleSeed = promptText || `Worksheet: ${imageName}`;
                if (!worksheetSession) worksheetSession = createNewSession(titleSeed.slice(0, 42));
                else if (worksheetSession.messages.length === 0) worksheetSession.title = titleSeed.slice(0, 42);

                const recognized = String(worksheetResult.text || '').slice(0, 16000);
                const userContent = `${promptText || 'Please complete the questions in this worksheet and show the work.'}\n\n[Image attachment: ${imageName}]\n\nLocally recognized worksheet text (check for OCR errors):\n${recognized || '(No reliable text was recognized.)'}`;
                worksheetSession.messages.push({ role: 'user', content: userContent });
                worksheetSession.updatedAt = new Date().toISOString();
                appendMessageBubble('user', userContent, [], worksheetSession.messages.length - 1);

                const worksheetAnswer = String(worksheetResult.markdown || 'The local worksheet analyzer could not produce a result. Please inspect the enhanced previews and try a closer image.');
                worksheetSession.messages.push({
                    role: 'assistant', content: worksheetAnswer,
                    sources: Array.isArray(worksheetResult.sources) ? worksheetResult.sources : []
                });
                worksheetSession.updatedAt = new Date().toISOString();
                appendMessageBubble('assistant', worksheetAnswer, worksheetSession.messages.at(-1).sources || []);
                appendWorksheetPreviews(worksheetResult.previews || []);
                await persistSession(worksheetSession);
                showNetworkToast(worksheetResult.ok ? 'Worksheet analysis finished. Check the answers and OCR text.' : 'Image enhancement finished; some text needs a closer photo.');
                return;
            }
        }

        let session = getActiveSession();
        const titleSeed = promptText || `Image: ${imageName}`;
        if (!session) {
            session = createNewSession(titleSeed.slice(0, 42));
        } else if (session.messages.length === 0) {
            session.title = titleSeed.slice(0, 42);
        }

        const newIndex = session.messages.length;
        session.messages.push({ role: 'user', content: messageContent });
        session.updatedAt = new Date().toISOString();

        appendMessageBubble('user', messageContent, [], newIndex);
        await runAssistantTurn(session);
    }

    function attachChatImage(file) {
        if (!file) return;
        const accepted = /^image\/(png|jpeg|webp|bmp|tiff|gif)$/i.test(file.type || '');
        if (!accepted) {
            showNetworkToast('Choose a PNG, JPEG, WebP, BMP, TIFF, or GIF image.');
            return;
        }
        if (file.size > 7 * 1024 * 1024) {
            showNetworkToast('Choose an image smaller than 7 MB.');
            return;
        }
        const reader = new FileReader();
        reader.onload = () => {
            if (typeof reader.result !== 'string') return;
            pendingChatImageDataUrl = reader.result;
            pendingChatImageName = file.name || 'uploaded-image';
            const preview = document.getElementById('chatImagePreview');
            if (preview) {
                preview.innerHTML = `<img src="${reader.result}" alt="Selected image preview"><span>${escapeHTML(pendingChatImageName)}</span><button type="button" class="remove-chat-image-btn" aria-label="Remove image" title="Remove image">${CLOSE_SMALL_SVG}</button>`;
                preview.hidden = false;
            }
            updateSendButtonState();
        };
        reader.onerror = () => showNetworkToast('Could not read that image file.');
        reader.readAsDataURL(file);
    }


    function applyTheme(theme, persist = true) {
        const value = ['dark', 'light', 'system'].includes(theme) ? theme : 'system';
        document.documentElement.dataset.theme = value;
        const select = document.getElementById('themeSelect');
        if (select && select.value !== value) select.value = value;
        if (persist) {
            try {
                localStorage.setItem(STORAGE_KEYS.THEME, value);
            } catch (_) {
            }
        }
    }

    function initializeTheme() {
        let savedTheme = 'system';
        try {
            savedTheme = localStorage.getItem(STORAGE_KEYS.THEME) || 'system';
        } catch (_) {
        }
        applyTheme(savedTheme, false);
        const select = document.getElementById('themeSelect');
        if (select && !select.dataset.bound) {
            select.dataset.bound = 'true';
            select.addEventListener('change', () => applyTheme(select.value));
        }
    }

    function downloadCodeBlockToDevice(button) {
        const block = button.closest('.code-block');
        const codeElement = block?.querySelector('pre code');
        if (!codeElement) return;
        const language = block.querySelector('.code-lang')?.textContent || 'text';
        const filename = defaultCodeFilename(language);
        const blob = new Blob([codeElement.textContent || ''], { type: 'text/plain;charset=utf-8' });
        const url = URL.createObjectURL(blob);
        const anchor = document.createElement('a');
        anchor.href = url;
        anchor.download = filename;
        anchor.hidden = true;
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
        showNetworkToast(`Downloading ${filename}.`);
    }

    function defaultCodeFilename(language) {
        const extensions = {
            python: 'py', py: 'py', python3: 'py', javascript: 'js', js: 'js', mjs: 'mjs', cjs: 'cjs', node: 'js', typescript: 'ts', ts: 'ts',
            tsx: 'tsx', jsx: 'jsx', html: 'html', css: 'css', json: 'json', sql: 'sql',
            java: 'java', swift: 'swift', c: 'c', cpp: 'cpp', 'c++': 'cpp', csharp: 'cs',
            'c#': 'cs', rust: 'rs', go: 'go', ruby: 'rb', php: 'php', bash: 'sh', shell: 'sh',
            kotlin: 'kt', dart: 'dart', lua: 'lua', r: 'r', julia: 'jl', perl: 'pl',
            powershell: 'ps1', text: 'txt'
        };
        const ext = extensions[String(language || '').toLowerCase()] || 'txt';
        return `main.${ext}`;
    }

    async function saveCodeBlockToWorkspace(button) {
        const block = button.closest('.code-block');
        const codeElement = block?.querySelector('pre code');
        if (!codeElement) return;
        const language = block.querySelector('.code-lang')?.textContent || 'text';
        const filename = window.prompt('Save this code as a project file:', defaultCodeFilename(language));
        if (!filename) return;
        if (filename.includes('\\') || filename.startsWith('/') || filename.split('/').some((part) => part === '..' || part.startsWith('.'))) {
            showNetworkToast('Use a safe relative filename inside the Kezlo workspace.');
            return;
        }
        try {
            const workspaceId = getKezloWorkspaceId();
            let listing = null;
            if (isAuthenticated()) {
                listing = await listSupabaseWorkspaceFiles();
            } else {
                const listUrl = window.location.protocol === 'file:'
                    ? `http://127.0.0.1:8000/kezloapi/v1/tools/files?workspace_id=${encodeURIComponent(workspaceId)}`
                    : `/kezloapi/v1/tools/files?workspace_id=${encodeURIComponent(workspaceId)}`;
                const listResponse = await fetch(listUrl, { cache: 'no-store' });
                if (listResponse.ok) listing = await listResponse.json();
            }
            if (Array.isArray(listing?.files) && listing.files.some((item) => item.path === filename)) {
                if (!window.confirm(`${filename} already exists in this workspace. Replace it?`)) return;
            }
            const result = await callKezloTools('/kezloapi/v1/tools/files/create', {
                files: [{ path: filename, content: codeElement.textContent || '' }]
            });
            const destination = result.storage === 'supabase'
                ? 'your private Supabase cloud workspace'
                : 'your temporary Kezlo workspace';
            showNetworkToast(`Saved ${result.created_files?.[0]?.path || filename} to ${destination}.`);
            const oldText = button.textContent;
            button.textContent = 'Saved';
            window.setTimeout(() => { if (button.isConnected) button.textContent = oldText; }, 1500);
        } catch (error) {
            showNetworkToast(error?.message || 'Could not save that code file.');
        }
    }

    async function processAuthSubmission() {
        const userVal = document.getElementById('authUsername')?.value || '';
        const passVal = document.getElementById('authPassword')?.value || '';
        const feedbackEl = document.getElementById('authFeedback');
        const submitBtn = document.getElementById('authSubmitBtn');

        if (feedbackEl) {
            feedbackEl.textContent = '';
            feedbackEl.hidden = true;
            feedbackEl.classList.remove('success');
        }
        if (submitBtn) submitBtn.disabled = true;

        try {
            await handleAuthSubmit(authModalMode, userVal, passVal);
            closeAuthModal();
        } catch (err) {
            if (feedbackEl) {
                feedbackEl.hidden = false;
                feedbackEl.textContent = err.message || 'Authentication failed.';
            }
        } finally {
            if (submitBtn) submitBtn.disabled = false;
        }
    }

    function setWebSearchState(enabled) {
        webSearchEnabled = Boolean(enabled);
        if (webSearchEnabled && (internetConnection.state === 'offline' || navigator.onLine === false)) {
            webSearchEnabled = false;
            showNetworkToast('No internet connection. Web search is paused; Kezlo will use its local knowledge instead.');
        }
        const pill = document.getElementById('activeToolPill');
        const menuItem = document.getElementById('webSearchMenuItem');
        const plusPopover = document.getElementById('plusPopoverMenu');
        const plusBtn = document.getElementById('plusToolBtn');
        const settingsToggle = document.getElementById('webSearchSettingsToggle');

        if (pill) pill.hidden = !webSearchEnabled;
        if (menuItem) menuItem.classList.toggle('active', webSearchEnabled);
        if (settingsToggle) settingsToggle.checked = webSearchEnabled;
        if (plusPopover) setPopoverOpen(plusPopover, false);
        if (plusBtn) plusBtn.classList.remove('open');
    }

    function showNetworkToast(message) {
        const toast = document.getElementById('networkToast');
        if (!toast) return;
        toast.textContent = message;
        toast.hidden = false;
        if (networkToastTimer) window.clearTimeout(networkToastTimer);
        networkToastTimer = window.setTimeout(() => { toast.hidden = true; }, 5200);
    }

    function settingsEndpoint(path) {
        return window.location.protocol === 'file:'
            ? `http://127.0.0.1:8000${path}`
            : path;
    }

    function updateConnectivityUI(payload = {}) {
        const state = internetConnection.state;
        const localServer = internetConnection.localServer;
        const internetPill = document.getElementById('settingsConnectionStatus');
        const internetDescription = document.getElementById('settingsConnectionDescription');
        const serverPill = document.getElementById('settingsServerStatus');
        const serverDescription = document.getElementById('settingsServerDescription');
        const lastChecked = document.getElementById('settingsLastChecked');

        const stateMeta = {
            online: { label: 'Connected', description: 'Internet access is available. Web search can be used.' },
            offline: { label: 'Offline', description: 'No internet connection. Web search is paused; local Kezlo features remain available.' },
            unknown: { label: 'Unknown', description: 'Kezlo could not verify internet access. Local chat remains available if the server is running.' },
            checking: { label: 'Checking', description: 'Checking internet connectivity…' }
        };
        const meta = stateMeta[state] || stateMeta.unknown;
        if (internetPill) {
            internetPill.className = `connection-status-pill ${state}`;
            internetPill.innerHTML = `<span class="connection-status-dot"></span>${meta.label}`;
        }
        if (internetDescription) internetDescription.textContent = meta.description;

        const serverOnline = localServer === true;
        if (serverPill) {
            const serverState = localServer === 'checking' ? 'checking' : serverOnline ? 'online' : 'offline';
            serverPill.className = `connection-status-pill ${serverState}`;
            serverPill.innerHTML = `<span class="connection-status-dot"></span>${localServer === 'checking' ? 'Checking' : serverOnline ? 'Running' : 'Unavailable'}`;
        }
        if (serverDescription) {
            serverDescription.textContent = localServer === 'checking'
                ? 'Checking the local Kezlo server…'
                : serverOnline
                    ? 'Kezlo’s application service is reachable.'
                    : 'Kezlo could not reach its application service. Check your connection and try again.';
        }
        if (lastChecked) {
            lastChecked.textContent = internetConnection.checkedAt
                ? `Last checked: ${new Date(internetConnection.checkedAt).toLocaleTimeString()}`
                : 'Last checked: not yet';
        }

    }

    async function checkInternetConnectivity(options = {}) {
        if (internetConnection.checkingPromise) return internetConnection.checkingPromise;
        const previousState = internetConnection.state;
        internetConnection.state = 'checking';
        internetConnection.localServer = 'checking';
        updateConnectivityUI();

        internetConnection.checkingPromise = (async () => {
            const controller = new AbortController();
            const timeoutId = window.setTimeout(() => controller.abort(), 5000);
            try {
                const response = await fetch(settingsEndpoint('/kezloapi/v1/connectivity'), {
                    method: 'GET',
                    cache: 'no-store',
                    signal: controller.signal,
                    headers: { 'Accept': 'application/json' }
                });
                if (!response.ok) throw new Error(`Connectivity check failed (${response.status})`);
                const payload = await response.json();
                internetConnection.localServer = true;
                internetConnection.state = payload.internet_connected ? 'online' : 'offline';
                internetConnection.checkedAt = payload.checked_at || new Date().toISOString();
                updateConnectivityUI(payload);

                if (internetConnection.state === 'offline') {
                    if (webSearchEnabled) setWebSearchState(false);
                    if (previousState !== 'offline' && options.notify !== false) {
                        showNetworkToast('Internet connection lost. Kezlo switched to offline mode; local chat is still available.');
                    }
                } else if (internetConnection.state === 'online' && previousState === 'offline' && options.notify !== false) {
                    showNetworkToast('Internet connection restored. Kezlo is online again.');
                }
                return internetConnection;
            } catch (error) {
                internetConnection.localServer = false;
                internetConnection.state = navigator.onLine === false ? 'offline' : 'unknown';
                internetConnection.checkedAt = new Date().toISOString();
                updateConnectivityUI();
                if (previousState !== 'offline' && internetConnection.state === 'offline' && options.notify !== false) {
                    showNetworkToast('Internet connection lost. Kezlo will use local mode where available.');
                }
                return internetConnection;
            } finally {
                window.clearTimeout(timeoutId);
                internetConnection.checkingPromise = null;
            }
        })();
        return internetConnection.checkingPromise;
    }

    function openSettings(section = 'general') {
        const overlay = document.getElementById('settingsOverlay');
        if (!overlay) return;
        overlay.hidden = false;
        overlay.setAttribute('aria-hidden', 'false');
        document.body.classList.add('settings-open');
        setSettingsSection(section);
        updateConnectivityUI();
        const closeBtn = document.getElementById('settingsCloseBtn');
        if (closeBtn) closeBtn.focus();
        checkInternetConnectivity({ notify: false });
    }

    function closeSettings() {
        const overlay = document.getElementById('settingsOverlay');
        if (!overlay) return;
        overlay.hidden = true;
        overlay.setAttribute('aria-hidden', 'true');
        document.body.classList.remove('settings-open');
        document.querySelector('.sidebar-settings-btn')?.classList.remove('open');
    }

    function setSettingsSection(sectionName) {
        const valid = ['general', 'connection', 'training'];
        const section = valid.includes(sectionName) ? sectionName : 'general';
        document.querySelectorAll('[data-settings-section]').forEach((button) => {
            const active = button.dataset.settingsSection === section;
            button.classList.toggle('active', active);
            if (active) button.setAttribute('aria-current', 'page');
            else button.removeAttribute('aria-current');
        });
        document.querySelectorAll('[data-settings-panel]').forEach((panel) => {
            const active = panel.dataset.settingsPanel === section;
            panel.hidden = !active;
            panel.classList.toggle('active', active);
        });
        if (section === 'training') {
            refreshBackgroundTrainingStatus();
            if (!window.kezloTrainingStatusTimer) window.kezloTrainingStatusTimer = window.setInterval(() => {
                const panel = document.querySelector('[data-settings-panel=\"training\"]');
                if (panel && !panel.hidden) refreshBackgroundTrainingStatus();
            }, 5000);
        }
    }


    async function refreshBackgroundTrainingStatus() {
        const title = document.getElementById('trainingStatusTitle');
        const description = document.getElementById('trainingStatusDescription');
        const progressDescription = document.getElementById('trainingProgressDescription');
        const sync = document.getElementById('trainingSyncStatus');
        const log = document.getElementById('trainingLog');
        const button = document.getElementById('startBackgroundTrainingBtn');
        if (!title || !description || !sync || !log || !button) return;
        try {
            const response = await fetch(settingsEndpoint('/kezloapi/v1/training/status'), { cache: 'no-store' });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || 'Local background training is unavailable.');
            const running = data.status === 'running';
            title.textContent = running ? 'Training is running' : `Training ${data.status || 'idle'}`;
            description.textContent = data.last_error || (data.finished_at ? `Last finished: ${new Date(data.finished_at).toLocaleString()}` : 'Training continues in the background while the local Kezlo process stays running.');
            if (progressDescription) progressDescription.textContent = `${data.phase || data.status || 'Idle'} · ${Number(data.progress || 0)}%`;
            sync.textContent = data.last_sync_error ? `Supabase sync issue (will retry): ${data.last_sync_error}` : data.last_sync_at ? `Last Supabase sync: ${new Date(data.last_sync_at).toLocaleString()}` : 'Waiting for the first Supabase sync.';
            log.textContent = Array.isArray(data.log) && data.log.length ? data.log.join('\n') : 'No training activity yet.';
            button.disabled = running;
            button.textContent = running ? 'Training…' : 'Start training';
        } catch (error) {
            title.textContent = 'Local training unavailable';
            description.textContent = error.message;
            sync.textContent = 'Start Kezlo with setup_local.py and configure Supabase server credentials to enable background synchronization.';
            button.disabled = true;
        }
    }

    async function startBackgroundTraining() {
        const button = document.getElementById('startBackgroundTrainingBtn');
        const profile = document.getElementById('trainingProfileSelect')?.value || 'laptop';
        if (button) { button.disabled = true; button.textContent = 'Starting…'; }
        try {
            const response = await fetch(settingsEndpoint('/kezloapi/v1/training/start'), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ profile })
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || data.reason || 'Could not start background training.');
            await refreshBackgroundTrainingStatus();
        } catch (error) {
            showNetworkToast(error.message);
            if (button) { button.disabled = false; button.textContent = 'Start training'; }
        }
    }

    function initConnectivityMonitoring() {
        updateConnectivityUI();
        checkInternetConnectivity({ notify: false });
        window.addEventListener('offline', () => {
            const previous = internetConnection.state;
            internetConnection.state = 'offline';
            internetConnection.checkedAt = new Date().toISOString();
            if (webSearchEnabled) setWebSearchState(false);
            updateConnectivityUI();
            if (previous !== 'offline') showNetworkToast('Internet connection lost. Kezlo switched to offline mode; local chat is still available.');
        });
        window.addEventListener('online', () => {
            checkInternetConnectivity();
        });
        if (!window.__KEZLO_CONNECTIVITY_TIMER__) {
            window.__KEZLO_CONNECTIVITY_TIMER__ = window.setInterval(() => {
                checkInternetConnectivity();
            }, 12000);
        }
    }

    function initKezloApp() {
        injectDynamicStyles();
        initializeTheme();
        ensureWebSearchToolUI();
        closeAuthModal();
        closeConfirmModal();
        initConnectivityMonitoring();

        localStorage.removeItem('kezlo_auth_token');
        localStorage.removeItem('kezlo_auth_user');
        currentUser = null;
        supabaseSession = null;
        sessions = [];
        activeSessionId = null;
        clearGuestStorage();
        applyAvatarToUI(null);

        updateAccountUI();
        renderSessionList();
        renderActiveConversation();
        initializeSupabaseAuth().catch(() => {});

        const inputEl = document.getElementById('promptInput');
        const sendBtn = document.getElementById('sendBtn');

        if (sendBtn) {
            sendBtn.addEventListener('click', handleSendPrompt);
        }

        if (inputEl) {
            inputEl.addEventListener('keydown', (e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    handleSendPrompt();
                }
            });
            inputEl.addEventListener('input', () => {
                inputEl.style.height = 'auto';
                inputEl.style.height = `${Math.min(inputEl.scrollHeight, 180)}px`;
                updateSendButtonState();
            });
        }

        const attachImageBtn = document.getElementById('attachImageBtn');
        const chatImageInput = document.getElementById('chatImageInput');
        if (attachImageBtn && chatImageInput) {
            attachImageBtn.addEventListener('click', () => chatImageInput.click());
            chatImageInput.addEventListener('change', (event) => {
                attachChatImage(event.target.files?.[0]);
                event.target.value = '';
            });
        }

        updateSendButtonState();

        const webSearchSettingsToggle = document.getElementById('webSearchSettingsToggle');
        if (webSearchSettingsToggle) {
            webSearchSettingsToggle.addEventListener('change', () => {
                setWebSearchState(webSearchSettingsToggle.checked);
            });
        }

        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape') {
                const settings = document.getElementById('settingsOverlay');
                if (settings && !settings.hidden) closeSettings();
            }
        });

        const authForm = document.getElementById('authForm');
        if (authForm) {
            authForm.addEventListener('submit', async (e) => {
                e.preventDefault();
                await processAuthSubmission();
            });
        }

        const avatarInput = document.getElementById('avatarFileInput');
        if (avatarInput) {
            avatarInput.addEventListener('change', (e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                if (file.size > 700 * 1024) {
                    showNetworkToast('Choose a profile picture smaller than 700 KB.');
                    e.target.value = '';
                    return;
                }
                const reader = new FileReader();
                reader.onload = () => {
                    if (typeof reader.result === 'string') {
                        saveAvatarToAccount(reader.result);
                    }
                };
                reader.readAsDataURL(file);
            });
        }

        document.addEventListener('click', async (e) => {
            const target = e.target;
            if (!(target instanceof Element)) return;

            if (target.closest('#openLoginBtn')) {
                openAuthModal('login');
                return;
            }
            if (target.closest('#openSignupBtn')) {
                openAuthModal('signup');
                return;
            }
            if (target.closest('#logoutBtn')) {
                logoutUser();
                return;
            }
            if (target.closest('#closeAuthModalBtn') || target.id === 'authModalBackdrop') {
                closeAuthModal();
                return;
            }
            if (target.closest('#authSwitchBtn')) {
                openAuthModal(authModalMode === 'login' ? 'signup' : 'login');
                return;
            }
            if (target.closest('#togglePasswordBtn')) {
                const passInput = document.getElementById('authPassword');
                const toggleBtn = document.getElementById('togglePasswordBtn');
                if (passInput) {
                    const show = passInput.type === 'password';
                    passInput.type = show ? 'text' : 'password';
                    if (toggleBtn) toggleBtn.innerHTML = show ? EYE_OFF_ICON_SVG : EYE_ICON_SVG;
                }
                return;
            }
            if (target.closest('#profileAuthActionBtn')) {
                closeSettings();
                if (isAuthenticated()) logoutUser();
                else openAuthModal('login');
                return;
            }
            if (target.closest('#changeAvatarBtn')) {
                closeSettings();
                const input = document.getElementById('avatarFileInput');
                if (input) input.click();
                return;
            }
            if (target.closest('#clearAllChatsBtn')) {
                closeSettings();
                openConfirmModal();
                return;
            }
            if (target.closest('#cancelClearChatsBtn') || target.id === 'confirmModalBackdrop') {
                closeConfirmModal();
                return;
            }
            if (target.closest('#confirmClearChatsBtn')) {
                await clearAllSessions();
                closeConfirmModal();
                return;
            }
            if (target.closest('.new-chat-btn') || target.closest('#newChatBtn') || target.closest('#floatingNewChatBtn')) {
                document.body.classList.remove('sidebar-open');
                createNewSession('New Chat');
                return;
            }
            if (target.closest('#closeSidebarBtn') || target.closest('#openSidebarBtn') || target.closest('#sidebarBackdrop')) {
                if (window.innerWidth <= 768) {
                    document.body.classList.toggle('sidebar-open');
                } else {
                    document.body.classList.toggle('sidebar-closed');
                }
                return;
            }
            if (target.closest('#settingsCloseBtn') || target.id === 'settingsOverlay') {
                closeSettings();
                return;
            }
            if (target.closest('[data-settings-section]')) {
                setSettingsSection(target.closest('[data-settings-section]').dataset.settingsSection);
                return;
            }
            if (target.closest('#startBackgroundTrainingBtn')) {
                startBackgroundTraining();
                return;
            }
            if (target.closest('#retryConnectivityBtn')) {
                checkInternetConnectivity();
                return;
            }
            if (target.closest('#settingsMenuBtn') || target.closest('.sidebar-settings-btn')) {
                const btn = target.closest('#settingsMenuBtn') || target.closest('.sidebar-settings-btn');
                btn?.classList.add('open');
                openSettings('general');
                return;
            }
            if (target.closest('#plusToolBtn')) {
                const popover = document.getElementById('plusPopoverMenu');
                const btn = target.closest('#plusToolBtn');
                const willOpen = popover ? popover.hidden : false;
                setPopoverOpen(popover, willOpen);
                if (btn) btn.classList.toggle('open', willOpen);
                return;
            }
            if (target.closest('#cloneWebsiteMenuItem')) {
                const popover = document.getElementById('plusPopoverMenu');
                if (popover) setPopoverOpen(popover, false);
                const dialog = document.getElementById('cloneWebsiteDialog');
                if (dialog) {
                    dialog.hidden = false;
                    document.getElementById('cloneWebsiteUrl')?.focus();
                }
                return;
            }
            if (target.closest('#cloneWebsiteClose') || target.id === 'cloneWebsiteDialog') {
                const dialog = document.getElementById('cloneWebsiteDialog');
                if (dialog) dialog.hidden = true;
                return;
            }
            if (target.closest('#cloneWebsiteStart')) {
                runWebsiteClone();
                return;
            }
            if (target.closest('#webSearchMenuItem')) {
                setWebSearchState(!webSearchEnabled);
                return;
            }
            if (target.closest('#activeToolPill')) {
                setWebSearchState(false);
                return;
            }
            if (target.closest('.remove-chat-image-btn')) {
                pendingChatImageDataUrl = '';
                pendingChatImageName = '';
                const preview = document.getElementById('chatImagePreview');
                if (preview) { preview.hidden = true; preview.innerHTML = ''; }
                updateSendButtonState();
                return;
            }
            if (target.closest('.download-code-btn')) {
                downloadCodeBlockToDevice(target.closest('.download-code-btn'));
                return;
            }
            if (target.closest('.save-code-file-btn')) {
                await saveCodeBlockToWorkspace(target.closest('.save-code-file-btn'));
                return;
            }
            if (target.closest('.copy-code-btn')) {
                const block = target.closest('.code-block');
                const codeEl = block?.querySelector('code');
                const btn = target.closest('.copy-code-btn');
                if (codeEl && btn) {
                    copyTextWithFeedback(codeEl.textContent || '', btn);
                }
                return;
            }

            const plusPopover = document.getElementById('plusPopoverMenu');
            if (plusPopover && !plusPopover.hidden && !target.closest('.plus-menu-wrapper')) {
                setPopoverOpen(plusPopover, false);
                document.getElementById('plusToolBtn')?.classList.remove('open');
            }
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initKezloApp);
    } else {
        initKezloApp();
    }

})();