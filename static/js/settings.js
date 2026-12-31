document.addEventListener('DOMContentLoaded', function() {
    const settingsRoot = document.getElementById('settings-root');
    let currentSettings = null;
    let currentOverrides = null;
    let traktStatus = { enabled: false, connected: false, configured: false, env_controlled: false };
    let trackingStatus = {
        provider: 'none',
        provider_label: 'None',
        enabled: false,
        env_controlled: false,
        providers: {
            trakt: { connected: false, configured: true, env_controlled: false },
            simkl: { connected: false, configured: false, env_controlled: false },
            watchlo: { connected: false, configured: true, env_controlled: false }
        }
    };
    const isCinema = document.body.classList.contains('cinema-mode');

    const HEROUI_SERVICE_LOGOS = {
        'Plex Configuration':     { service: 'plex',     logo: '/static/logos/plex.svg' },
        'Jellyfin Configuration': { service: 'jellyfin', logo: '/static/logos/jellyfin.svg' },
        'Emby Configuration':     { service: 'emby',     logo: '/static/logos/emby.svg' },
    };
    const HEROUI_FIELD_ICONS = {
        'plex.url':                     'fa-globe',
        'jellyfin.url':                 'fa-globe',
        'emby.url':                     'fa-globe',
        'seerr.url':                    'fa-globe',
        'seerr.api_key':                'fa-key',
        'ombi.url':                     'fa-globe',
        'ombi.api_key':                 'fa-key',
        'tmdb.api_key':                 'fa-key',
        'auth.relying_party_id':        'fa-id-card',
        'auth.relying_party_origin':    'fa-globe',
        'features.default_poster_text': 'fa-font',
    };

    function getCsrfToken() {
        const token = document.querySelector('meta[name="csrf-token"]');
        return token ? token.getAttribute('content') : null;
    }

    function getNestedValue(obj, path) {
        return path.split('.').reduce((curr, key) => {
            if (curr === null || curr === undefined) return null;
            const value = curr[key];
            if (Array.isArray(value)) {
                return value.join(',');
            }
            return value;
        }, obj);
    }

    function setNestedValue(obj, path, value) {
        const keys = path.split('.');
        const lastKey = keys.pop();
        const target = keys.reduce((curr, key) => {
            if (!(key in curr)) {
                curr[key] = {};
            }
            return curr[key];
        }, obj);

        if (path.includes('poster_users') && typeof value === 'string') {
            target[lastKey] = value.split(',').map(item => item.trim()).filter(Boolean);
        } else {
            target[lastKey] = value;
        }

        return obj;
    }

    // Keep both live regions mounted. A second save must not obscure an error.
    const notice = document.getElementById('settingsNotice');
    const problem = document.getElementById('settingsError');
    let noticeTimer;
    function showNotice(message, kind) {
        clearTimeout(noticeTimer);
        notice.dataset.kind = kind;
        notice.textContent = message;
        noticeTimer = setTimeout(() => { notice.textContent = ''; }, kind === 'success' ? 2600 : 5000);
    }
    window.showMessage = message => showNotice(message, 'info');
    window.showSuccess = message => showNotice(message, 'success');
    window.showError = message => {
        notice.textContent = '';
        problem.textContent = message;
        problem.parentElement.classList.add('visible');
    };
    problem.nextElementSibling.addEventListener('click', () => {
        problem.textContent = '';
        problem.parentElement.classList.remove('visible');
    });

    function saveLabel(key) {
        const labels = {
            'plex.token': 'Plex token',
            'plex.movie_libraries': 'Movie libraries',
            'seerr.api_key': 'Seerr API key',
            'ombi.api_key': 'Ombi API key',
            'clients.tvs.blacklist.mac_addresses': 'TV blacklist'
        };
        return labels[key] || fieldsByKey.get(key)?.label.replace(/^Enable /, '') || 'TV';
    }

    function saved(key, value) {
        const label = saveLabel(key);
        showSuccess(typeof value === 'boolean' ? `${label} ${value ? 'on' : 'off'}` : `${label} saved`);
    }

    function createInput(type, value, disabled, onChange, placeholder = '') {
        const input = document.createElement('input');
        input.type = type;
        input.disabled = disabled;
        input.className = 'setting-input';

        if (value === '***') {
            input.value = '';
            input.placeholder = placeholder || 'Configured';
        } else {
            input.value = value || '';
            input.placeholder = placeholder;
        }

        if (!disabled && onChange) {
            input.addEventListener('change', async () => {
                const newVal = input.value;
                if (newVal === '' && value === '***') return;
                const ok = await onChange(newVal);
                if (input.value !== newVal) return;
                if (ok === false) input.setAttribute('aria-invalid', 'true');
                else input.removeAttribute('aria-invalid');
            });
        }
        return input;
    }

    function createToggle(checked, disabled, isEnvEnabled, onChange) {
        const toggle = document.createElement('button');
        toggle.type = 'button';
        toggle.className = 'toggle';
        toggle.setAttribute('role', 'switch');
        function setChecked(value) {
            toggle.classList.toggle('active', value);
            toggle.setAttribute('aria-checked', String(value));
        }
        setChecked(Boolean(checked || isEnvEnabled));
        toggle.disabled = Boolean(disabled);
        if (!disabled) {
            toggle.addEventListener('click', async () => {
                if (toggle.hasAttribute('aria-busy')) return;
                const next = !toggle.classList.contains('active');
                toggle.setAttribute('aria-busy', 'true');
                setChecked(next);
                try {
                    if (await onChange(next) === false) setChecked(!next);
                } finally {
                    toggle.removeAttribute('aria-busy');
                }
            });
        } else {
            toggle.classList.add('disabled');
            toggle.title = 'This setting is controlled by environment variables';
        }

        return toggle;
    }

    async function handleSettingChange(key, value, silent = false) {
    	try {
            if (currentOverrides && getNestedValue(currentOverrides, key)) {
            	showError('Cannot modify environment-controlled setting');
                return false;
            }

            if (key.includes('poster_users') && typeof value === 'string') {
            	value = value.split(',').map(item => item.trim()).filter(Boolean);
            }

            if (key === 'features.poster_cinema_overlay') {
            	value = value === 'true';
            }

            const category = key.split('.')[0];
            const updateData = {};
            const keyParts = key.split('.');
            let current = updateData;

            for (let i = 1; i < keyParts.length - 1; i++) {
            	current[keyParts[i]] = {};
            	current = current[keyParts[i]];
            }
            current[keyParts[keyParts.length - 1]] = value;

            const csrfToken = getCsrfToken(); 

            if (!csrfToken) {
                throw new Error('Please refresh the page before saving.');
            }

            const response = await fetch(`/api/settings/${category}`, {
            	method: 'POST',
            	headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': csrfToken 
                },
            	body: JSON.stringify(updateData)
            });

            const result = await response.json().catch(() => null);
            if (!response.ok || !result || result.status === 'error') {
                throw new Error(result?.message || result?.error || 'Check your connection and try again.');
            }
            
            if (result.status === 'redirect') {
                showMessage(result.message || 'Redirecting to setup page...');
                setTimeout(() => {
                    window.location.href = result.redirect;
                }, 1500);
                return;
            }
            
            if (!silent) saved(key, value);
            setNestedValue(currentSettings, key, value);
            if (key === 'tmdb.enabled' && contentContainer.dataset.tab === 'integrations') {
                loadTabContent('integrations');
            }

            if (key === 'features.poster_display.mode') {
            	const preferredUserContainer = document.querySelector('.preferred-user-wrapper')?.parentElement;
            	if (preferredUserContainer) {
                    preferredUserContainer.innerHTML = '';
                    renderPreferredUserSelector(preferredUserContainer);
            	}
            }

            if (key === 'auth.passkey_enabled' || key === 'auth.enabled') {
                const activeTab = document.querySelector('.settings-tabs .tab.active');
                if (activeTab && activeTab.dataset.tab === 'auth') {
                    loadTabContent('auth');
                }
            }

	        return true;
        } catch (error) {
            showError(`Couldn’t save ${saveLabel(key)}. ${error.message}`);
            return false;
        }
    }

    async function saveUserPreference(key, value) {
        try {
            await saveViewerChoice(key, value);
            window.userPreferences = { ...window.userPreferences, [key]: value };
            saved(`features.${key}`, value);
            return true;
        } catch (error) {
            showError(`Couldn’t save ${saveLabel(`features.${key}`)}. ${error.message}`);
            return false;
        }
    }

    function createTraktIntegration(container) {
        const wrapper = document.createElement('div');
        wrapper.className = 'trakt-integration-wrapper';

        const button = document.createElement('button');
        button.className = 'trakt-connect-button';

        function updateButtonState(loading = false) {
            const isConnected = traktStatus.connected;
            const isEnvControlled = traktStatus.env_controlled;

            button.className = `trakt-connect-button ${isConnected ? 'connected' : ''} ${loading ? 'loading' : ''}`;
            if (loading) {
                button.innerHTML = `<i class="fa-solid fa-spinner fa-spin"></i> Processing...`;
                button.disabled = true;
            } else {
                button.innerHTML = `
                    <i class="fa-solid fa-${isConnected ? 'plug-circle-xmark' : 'plug'}"></i>
                    ${isConnected ? 'Disconnect from Trakt' : 'Connect Trakt Account'}
                `;
                button.disabled = isEnvControlled || (!isConnected && !traktStatus.configured);

                const wrapper = button.closest('.trakt-integration-wrapper'); 
                if (wrapper) {
                    let overrideIndicator = wrapper.querySelector('.env-override');
                    if (isEnvControlled) {
                        if (!overrideIndicator) {
                            overrideIndicator = document.createElement('div');
                            overrideIndicator.className = 'env-override';
                            overrideIndicator.textContent = 'Set by environment variable';
                            wrapper.appendChild(overrideIndicator);
                        }
                        button.title = 'Trakt is configured via environment variables';
                    } else {
                        if (overrideIndicator) {
                            overrideIndicator.remove(); 
                        }
                        button.removeAttribute('title');
                    }
                }
            }
        }

        function checkConnectionStatus() {
             console.log('Updating Trakt button state based on:', traktStatus);
             updateButtonState(false); 
             return traktStatus;
        }

        async function handleOAuthFlow(authorization) {
            const codeDialog = document.createElement('div');
            codeDialog.className = 'trakt-confirm-dialog';
            codeDialog.innerHTML = `
                <div class="dialog-content trakt-device-dialog">
                    <h3>Connect to Trakt</h3>
                    <p>Enter this code at Trakt to authorize Movie Roulette.</p>
                    <div class="trakt-device-code" aria-label="Trakt authorization code"></div>
                    <a class="submit-button trakt-verify-link" target="_blank" rel="noopener">Open Trakt</a>
                    <div class="dialog-note">
                        <i class="fa-solid fa-spinner fa-spin"></i>
                        Waiting for authorization...
                    </div>
                    <div class="dialog-buttons">
                        <button class="cancel-button">Cancel</button>
                    </div>
                </div>
            `;

            document.body.appendChild(codeDialog);

            const verificationUrl = new URL(authorization.verification_url);
            if (verificationUrl.protocol !== 'https:') {
                codeDialog.remove();
                throw new Error('Trakt returned an invalid verification URL');
            }
            codeDialog.querySelector('.trakt-device-code').textContent = authorization.user_code;
            const verifyLink = codeDialog.querySelector('.trakt-verify-link');
            verifyLink.href = verificationUrl.href;

            const popup = window.open(
                verificationUrl.href,
                'TraktAuth',
                'width=600,height=800'
            );

            if (!popup) {
                const note = codeDialog.querySelector('.dialog-note');
                note.innerHTML = '<i class="fa-solid fa-info-circle"></i> Open Trakt with the button above, then enter the displayed code.';
            }

            let stopped = false;
            let pollTimer;
            function removeDialog() {
                stopped = true;
                if (pollTimer) clearTimeout(pollTimer);
                if (popup && !popup.closed) {
                    popup.close();
                }
                codeDialog.remove();
                updateButtonState(false, false);
            }

            codeDialog.addEventListener('click', (e) => {
                if (e.target === codeDialog) {
                    removeDialog();
                }
            });

            codeDialog.querySelector('.cancel-button').addEventListener('click', removeDialog);

            const poll = async () => {
                if (stopped) return;
                try {
                    const response = await fetch('/trakt/poll', {
                        method: 'POST',
                        headers: { 'X-CSRFToken': getCsrfToken() }
                    });
                    const data = await response.json();
                    if (response.ok && data.status === 'success') {
                        stopped = true;
                        if (popup && !popup.closed) popup.close();
                        showSuccess('Successfully connected to Trakt');
                        codeDialog.remove();
                        await refreshTrackingStatus();
                        sessionStorage.setItem('collections_force_refresh', '1');
                        redrawTracking();
                        return;
                    }
                    if (response.status !== 202) {
                        throw new Error(data.error || 'Trakt authorization failed');
                    }
                    pollTimer = setTimeout(
                        poll,
                        (data.interval || authorization.interval || 5) * 1000
                    );
                } catch (error) {
                    removeDialog();
                    showError(error.message);
                }
            };
            pollTimer = setTimeout(poll, (authorization.interval || 5) * 1000);
        }

        async function handleDisconnect() {
            const confirmDialog = document.createElement('div');
            confirmDialog.className = 'trakt-confirm-dialog';
            confirmDialog.innerHTML = `
                <div class="dialog-content">
                    <h3>Disconnect from Trakt?</h3>
                    <p>This will remove the connection between Movie Roulette and your Trakt account.
                       Your Trakt history and ratings will remain unchanged.</p>
                    <div class="dialog-buttons">
                        <button class="cancel-button">Cancel</button>
                        <button class="disconnect-button">Disconnect</button>
                    </div>
                </div>
            `;

            document.body.appendChild(confirmDialog);

            function removeDialog() {
                confirmDialog.remove();
            }

            confirmDialog.addEventListener('click', (e) => {
                if (e.target === confirmDialog) {
                    removeDialog();
                }
            });

            confirmDialog.querySelector('.cancel-button').addEventListener('click', removeDialog);

            confirmDialog.querySelector('.disconnect-button').addEventListener('click', async () => {
                updateButtonState(false, true);
                removeDialog();

                try {
                    const response = await fetch('/trakt/disconnect');
                    const data = await response.json();

                    if (!response.ok) {
                        if (data.status === 'env_controlled') {
                            showError('Cannot disconnect: Trakt is configured via environment variables');
                            updateButtonState(true, false, true);
                        } else {
                            throw new Error(data.error || 'Failed to disconnect');
                        }
                    } else if (data.status === 'success') {
                        showSuccess('Successfully disconnected from Trakt');
                        traktStatus.connected = false;
                        checkConnectionStatus();
                        await refreshTrackingStatus();
                        sessionStorage.setItem('collections_force_refresh', '1');
                        redrawTracking();
                    }
                } catch (error) {
                    showError(error.message || 'Failed to disconnect from Trakt');
                    checkConnectionStatus();
                }
            });
        }

        button.addEventListener('click', async () => {
            const status = checkConnectionStatus();

            if (status.env_controlled) {
                return;
            }

            if (status.connected) {
                handleDisconnect();
            } else {
                updateButtonState(false, true);

                try {
                    const response = await fetch('/trakt/authorize', {
                        method: 'POST',
                        headers: { 'X-CSRFToken': getCsrfToken() }
                    });
                    if (!response.ok) {
                        const errorData = await response.json().catch(() => ({}));
                        throw new Error(errorData.error || 'Failed to initialize Trakt authorization');
                    }

                    const data = await response.json();
                    if (!data.user_code || !data.verification_url) {
                        throw new Error('Invalid Trakt authorization response');
                    }

                    await handleOAuthFlow(data);
                } catch (error) {
                    console.error('Trakt authorization error:', error);
                    showError(error.message || 'Failed to start Trakt authorization');
                    updateButtonState(false, false);
                }
            }
        });

        wrapper.appendChild(button);
        if (!traktStatus.configured && !traktStatus.connected) {
            const note = document.createElement('div');
            note.className = 'env-override';
            note.textContent = 'A custom Trakt Client ID also requires its Client Secret';
            wrapper.appendChild(note);
        }
        container.appendChild(wrapper);
        checkConnectionStatus();
    }

    async function refreshTrackingStatus() {
        const response = await fetch('/api/tracking/status', { cache: 'no-store' });
        if (!response.ok) throw new Error('Failed to load tracking status');
        trackingStatus = await response.json();
        const trakt = trackingStatus.providers?.trakt || {};
        traktStatus = {
            connected: Boolean(trakt.connected),
            configured: Boolean(trakt.configured),
            env_controlled: Boolean(trakt.env_controlled),
            enabled: trackingStatus.provider === 'trakt' && Boolean(trakt.connected)
        };
        if (currentSettings) {
            setNestedValue(currentSettings, 'tracking.provider', trackingStatus.provider);
        }
        return trackingStatus;
    }

    const TRACKING_SETUP_REQUIREMENTS = { trakt: 'Client Secret', simkl: 'Client ID' };
    const TRACKING_PROVIDER_LOGOS = {
        trakt: '/static/logos/trakt_logo.svg',
        simkl: '/static/logos/simkl_logo.svg',
        watchlo: '/static/logos/watchlo_logo.png'
    };

    function getTrackingOptionState(value, isActive) {
        if (value === 'none') {
            return { text: 'Off', icon: 'fa-regular fa-circle', className: '' };
        }
        const provider = trackingStatus.providers?.[value] || {};
        if (!provider.configured) {
            return {
                text: `Needs ${TRACKING_SETUP_REQUIREMENTS[value]}`,
                icon: 'fa-solid fa-triangle-exclamation',
                className: 'needs-setup'
            };
        }
        if (!provider.connected) {
            return { text: 'Not connected', icon: 'fa-regular fa-circle', className: '' };
        }
        // Every provider can hold a token at once, but only the selected one tracks anything.
        return isActive
            ? { text: 'Active', icon: 'fa-solid fa-circle', className: 'is-connected' }
            : { text: 'Signed in', icon: 'fa-regular fa-circle', className: '' };
    }

    function renderTrackingProvider(container) {
        const control = document.createElement('div');
        control.className = 'tracking-provider-control';
        control.setAttribute('role', 'group');
        control.setAttribute('aria-label', 'Tracking provider');

        [
            { value: 'none', label: 'None' },
            { value: 'trakt', label: 'Trakt' },
            { value: 'simkl', label: 'SIMKL' },
            { value: 'watchlo', label: 'Watchlo' }
        ].forEach(option => {
            const isActive = trackingStatus.provider === option.value;
            const state = getTrackingOptionState(option.value, isActive);
            const button = document.createElement('button');
            button.type = 'button';
            button.className = `tracking-provider-option${isActive ? ' active' : ''}`;
            button.setAttribute('aria-pressed', isActive ? 'true' : 'false');

            const name = document.createElement('span');
            name.className = 'tracking-provider-name';
            const logo = TRACKING_PROVIDER_LOGOS[option.value];
            if (logo) {
                const image = document.createElement('img');
                image.className = 'tracking-provider-logo';
                image.src = logo;
                image.alt = '';
                name.appendChild(image);
            } else {
                const mark = document.createElement('i');
                mark.className = 'fa-solid fa-ban tracking-provider-logo';
                name.appendChild(mark);
            }
            name.append(option.label);
            const status = document.createElement('span');
            status.className = `tracking-provider-state ${state.className}`.trim();
            status.innerHTML = `<i class="${state.icon}"></i>`;
            status.append(state.text);
            button.append(name, status);
            button.setAttribute('aria-label', `${option.label} - ${state.text}`);

            const unavailable = option.value !== 'none' && !trackingStatus.providers?.[option.value]?.configured;
            button.disabled = Boolean(trackingStatus.env_controlled || unavailable);
            if (unavailable) button.title = `Configure a ${option.label} ${TRACKING_SETUP_REQUIREMENTS[option.value]} first`;
            if (trackingStatus.env_controlled) button.title = 'Set by TRACKING_PROVIDER';

            button.addEventListener('click', async () => {
                if (option.value === trackingStatus.provider) return;
                control.querySelectorAll('button').forEach(item => { item.disabled = true; });
                status.className = 'tracking-provider-state';
                status.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
                status.append('Switching...');
                try {
                    const response = await fetch('/api/tracking/provider', {
                        method: 'PUT',
                        headers: {
                            'Content-Type': 'application/json',
                            'X-CSRFToken': getCsrfToken()
                        },
                        body: JSON.stringify({ provider: option.value })
                    });
                    const data = await response.json();
                    if (!response.ok) throw new Error(data.error || 'Failed to change tracking provider');
                    trackingStatus = data.tracking;
                    await refreshTrackingStatus();
                    sessionStorage.setItem('collections_force_refresh', '1');
                    showSuccess(`Tracking provider changed to ${trackingStatus.provider_label}`);
                    redrawTracking();
                } catch (error) {
                    showError(error.message || 'Failed to change tracking provider');
                    redrawTracking();
                }
            });
            control.appendChild(button);
        });

        container.appendChild(control);
        if (trackingStatus.env_controlled) {
            const indicator = document.createElement('div');
            indicator.className = 'env-override';
            indicator.textContent = 'Set by environment variable';
            container.appendChild(indicator);
        }
    }

    function createSimklIntegration(container) {
        const state = trackingStatus.providers?.simkl || {};
        const wrapper = document.createElement('div');
        wrapper.className = 'trakt-integration-wrapper simkl-integration-wrapper';
        const button = document.createElement('button');
        button.type = 'button';
        button.className = `trakt-connect-button${state.connected ? ' connected' : ''}`;

        const updateButton = (loading = false) => {
            button.disabled = Boolean(loading || state.env_controlled || !state.configured);
            button.className = `trakt-connect-button${state.connected ? ' connected' : ''}${loading ? ' loading' : ''}`;
            if (loading) {
                button.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Processing...';
            } else {
                button.innerHTML = `<i class="fa-solid fa-${state.connected ? 'plug-circle-xmark' : 'plug'}"></i> ${state.connected ? 'Disconnect from SIMKL' : 'Connect SIMKL Account'}`;
            }
        };

        const disconnect = async () => {
            updateButton(true);
            try {
                const response = await fetch('/simkl/disconnect', {
                    method: 'POST',
                    headers: { 'X-CSRFToken': getCsrfToken() }
                });
                const data = await response.json();
                if (!response.ok) throw new Error(data.error || 'Failed to disconnect Simkl');
                showSuccess('Successfully disconnected from Simkl');
                await refreshTrackingStatus();
                sessionStorage.setItem('collections_force_refresh', '1');
                redrawTracking();
            } catch (error) {
                showError(error.message || 'Failed to disconnect Simkl');
                updateButton(false);
            }
        };

        const connect = async () => {
            updateButton(true);
            try {
                const response = await fetch('/simkl/authorize', {
                    method: 'POST',
                    headers: { 'X-CSRFToken': getCsrfToken() }
                });
                const data = await response.json();
                if (!response.ok) throw new Error(data.error || 'Failed to start Simkl authorization');

                const dialog = document.createElement('div');
                dialog.className = 'trakt-confirm-dialog';
                dialog.innerHTML = `
                    <div class="dialog-content simkl-pin-dialog">
                        <h3>Connect to Simkl</h3>
                        <p>Enter this code at Simkl to authorize Movie Roulette.</p>
                        <div class="simkl-pin-code" aria-label="Simkl authorization code">${data.user_code}</div>
                        <a class="submit-button simkl-verify-link" href="${data.verification_uri}" target="_blank" rel="noopener">Open Simkl</a>
                        <div class="dialog-note"><i class="fa-solid fa-spinner fa-spin"></i> Waiting for authorization...</div>
                        <div class="dialog-buttons"><button class="cancel-button">Cancel</button></div>
                    </div>`;
                document.body.appendChild(dialog);

                let stopped = false;
                let pollTimer;
                const closeDialog = () => {
                    stopped = true;
                    if (pollTimer) clearTimeout(pollTimer);
                    dialog.remove();
                    updateButton(false);
                };
                dialog.querySelector('.cancel-button').addEventListener('click', closeDialog);
                dialog.addEventListener('click', event => {
                    if (event.target === dialog) closeDialog();
                });
                window.open(data.verification_uri, 'SimklAuth', 'width=600,height=800');

                const poll = async () => {
                    if (stopped) return;
                    try {
                        const pollResponse = await fetch('/simkl/poll', {
                            method: 'POST',
                            headers: { 'X-CSRFToken': getCsrfToken() }
                        });
                        const pollData = await pollResponse.json();
                        if (pollResponse.ok && pollData.status === 'success') {
                            stopped = true;
                            dialog.remove();
                            showSuccess('Successfully connected to Simkl');
                            await refreshTrackingStatus();
                            sessionStorage.setItem('collections_force_refresh', '1');
                            redrawTracking();
                            return;
                        }
                        if (pollResponse.status !== 202) {
                            throw new Error(pollData.error || 'Simkl authorization failed');
                        }
                        pollTimer = setTimeout(poll, (pollData.interval || data.interval || 5) * 1000);
                    } catch (error) {
                        closeDialog();
                        showError(error.message || 'Simkl authorization failed');
                    }
                };
                pollTimer = setTimeout(poll, (data.interval || 5) * 1000);
            } catch (error) {
                showError(error.message || 'Failed to connect Simkl');
                updateButton(false);
            }
        };

        button.addEventListener('click', () => state.connected ? disconnect() : connect());
        wrapper.appendChild(button);
        if (!state.configured) {
            const note = document.createElement('div');
            note.className = 'env-override';
            note.textContent = 'A Simkl Client ID is required';
            wrapper.appendChild(note);
        } else if (state.env_controlled) {
            const note = document.createElement('div');
            note.className = 'env-override';
            note.textContent = 'Set by environment variable';
            wrapper.appendChild(note);
        }
        container.appendChild(wrapper);
        updateButton(false);
    }

    function createWatchloIntegration(container) {
        const state = trackingStatus.providers?.watchlo || {};
        const wrapper = document.createElement('div');
        wrapper.className = 'trakt-integration-wrapper watchlo-integration-wrapper';
        const button = document.createElement('button');
        button.type = 'button';

        const updateButton = (loading = false) => {
            button.disabled = Boolean(loading || state.env_controlled);
            button.className = `trakt-connect-button${state.connected ? ' connected' : ''}${loading ? ' loading' : ''}`;
            button.innerHTML = loading
                ? '<i class="fa-solid fa-spinner fa-spin"></i> Processing...'
                : `<i class="fa-solid fa-${state.connected ? 'plug-circle-xmark' : 'plug'}"></i> ${state.connected ? 'Disconnect from Watchlo' : 'Connect Watchlo Account'}`;
        };

        const post = async (path, body = {}) => {
            const response = await fetch(path, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
                body: JSON.stringify(body)
            });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) throw new Error(data.error || 'Could not reach Movie Roulette. Try again.');
        };

        const finish = async message => {
            showSuccess(message);
            await refreshTrackingStatus();
            sessionStorage.setItem('collections_force_refresh', '1');
            redrawTracking();
        };

        const disconnect = async () => {
            updateButton(true);
            try {
                await post('/watchlo/disconnect');
                await finish('Successfully disconnected from Watchlo');
            } catch (error) {
                showError(error.message);
                updateButton(false);
            }
        };

        const connect = () => {
            const dialog = document.createElement('div');
            dialog.className = 'trakt-confirm-dialog';
            dialog.innerHTML = `
                <form class="dialog-content watchlo-token-dialog" role="dialog" aria-modal="true" aria-labelledby="watchloTitle">
                    <h3 id="watchloTitle">Connect to Watchlo</h3>
                    <p>In Watchlo, open <a href="https://watchlo.tv/settings?modal=api-tokens" target="_blank" rel="noopener">Settings, API tokens</a> and create a token. <strong>Read only</strong> access is enough.</p>
                    <div class="input-group">
                        <label for="watchloToken">API token</label>
                        <input type="password" id="watchloToken" class="setting-input" placeholder="wlo_..." autocomplete="off" autocapitalize="off" spellcheck="false" aria-describedby="watchloError" required>
                    </div>
                    <div class="watchlo-token-error" id="watchloError" role="alert"></div>
                    <div class="dialog-buttons">
                        <button type="button" class="cancel-button">Cancel</button>
                        <button type="submit" class="submit-button">Connect</button>
                    </div>
                </form>`;
            const input = dialog.querySelector('input');
            const errorText = dialog.querySelector('.watchlo-token-error');
            const submit = dialog.querySelector('.submit-button');
            const close = () => {
                dialog.remove();
                button.focus();
            };
            dialog.querySelector('.cancel-button').addEventListener('click', close);
            dialog.addEventListener('keydown', event => {
                if (event.key === 'Escape') close();
            });
            dialog.addEventListener('submit', async event => {
                event.preventDefault();
                submit.disabled = true;
                submit.textContent = 'Connecting...';
                errorText.textContent = '';
                try {
                    await post('/watchlo/connect', { token: input.value.trim() });
                    dialog.remove();
                    await finish('Successfully connected to Watchlo');
                } catch (error) {
                    errorText.textContent = error.message;
                    submit.disabled = false;
                    submit.textContent = 'Connect';
                    input.focus();
                }
            });
            document.body.appendChild(dialog);
            input.focus();
        };

        button.addEventListener('click', () => state.connected ? disconnect() : connect());
        wrapper.appendChild(button);
        if (state.env_controlled) {
            const note = document.createElement('div');
            note.className = 'env-override';
            note.textContent = 'Set by environment variable';
            wrapper.appendChild(note);
        }
        container.appendChild(wrapper);
        updateButton(false);
    }

    function renderTrackingConnection(container) {
        if (trackingStatus.provider === 'trakt') {
            createTraktIntegration(container);
        } else if (trackingStatus.provider === 'simkl') {
            createSimklIntegration(container);
        } else if (trackingStatus.provider === 'watchlo') {
            createWatchloIntegration(container);
        } else {
            const empty = document.createElement('div');
            empty.className = 'setting-description tracking-empty-state';
            empty.textContent = 'No external tracking account is active.';
            container.appendChild(empty);
        }
    }

    function renderSettingsSection(title, settings, envOverrides, fields) {
    	const section = document.createElement('div');
    	section.className = 'settings-section';

        const svcData = HEROUI_SERVICE_LOGOS[title];
        if (svcData) {
            section.dataset.service = svcData.service;
            const isEnabled = Boolean(getNestedValue(settings, `${svcData.service}.enabled`));
            const headerDiv = document.createElement('div');
            headerDiv.className = 'section-service-header';
            const logoImg = document.createElement('img');
            logoImg.src = svcData.logo;
            logoImg.className = 'section-service-logo';
            logoImg.alt = '';
            const headerInfo = document.createElement('div');
            headerInfo.className = 'section-header-info';
            const h2 = document.createElement('h2');
            h2.textContent = title.replace(' Configuration', '');
            headerInfo.appendChild(h2);
            const badge = document.createElement('span');
            badge.className = `section-status-badge ${isEnabled ? 'badge-active' : 'badge-inactive'}`;
            badge.textContent = isEnabled ? 'Active' : 'Inactive';
            headerInfo.appendChild(badge);
            headerDiv.appendChild(logoImg);
            headerDiv.appendChild(headerInfo);
            const credentialsFn = {
                plex:     () => ({ service: 'plex',     url: getNestedValue(currentSettings, 'plex.url'),      token:   getNestedValue(currentSettings, 'plex.token') }),
                jellyfin: () => ({ service: 'jellyfin', url: getNestedValue(currentSettings, 'jellyfin.url'),   api_key: getNestedValue(currentSettings, 'jellyfin.api_key') }),
                emby:     () => ({ service: 'emby',     url: getNestedValue(currentSettings, 'emby.url'),       api_key: getNestedValue(currentSettings, 'emby.api_key') }),
            }[svcData.service];
            if (credentialsFn) {
                headerDiv.appendChild(renderServiceTestButton(svcData.service, credentialsFn));
            }
            section.appendChild(headerDiv);
        } else {
            const h2 = document.createElement('h2');
            h2.textContent = title;
            section.appendChild(h2);
        }

        const fieldsBody = document.createElement('div');
        fieldsBody.className = 'section-fields-body';
        section.appendChild(fieldsBody);
        let fieldsParent = fieldsBody;
        let currentGroupName = null;

        fields.forEach(field => {
            if (field.adminOnly && !window.isAdminUser) return;

            if (title === 'General Features' && field.group && field.group !== currentGroupName) {
                currentGroupName = field.group;
                const groupEl = document.createElement('div');
                groupEl.className = 'feature-group';
                const groupTitleEl = document.createElement('div');
                groupTitleEl.className = 'feature-group-title';
                groupTitleEl.textContent = currentGroupName;
                groupEl.appendChild(groupTitleEl);
                fieldsBody.appendChild(groupEl);
                fieldsParent = groupEl;
            }

            const fieldContainer = document.createElement('div');
            fieldContainer.className = 'setting-field';
            fieldContainer.dataset.setting = field.key;

            const label = document.createElement('label');
            label.textContent = field.label;
            fieldContainer.appendChild(label);

            if (field.description) {
            	const description = document.createElement('div');
            	description.className = 'setting-description';
            	description.innerHTML = field.description;
            	fieldContainer.appendChild(description);
            }

            if (field.key === 'trakt.connect') {
                const defaultLabel = fieldContainer.querySelector('label');
                if (defaultLabel) defaultLabel.remove();
                const defaultDesc = fieldContainer.querySelector('.setting-description');
                 if (defaultDesc) defaultDesc.remove();

                const buttonLabel = document.createElement('label');
                buttonLabel.textContent = field.label || 'Trakt Account'; 
                fieldContainer.appendChild(buttonLabel);

            	createTraktIntegration(fieldContainer); 
            	fieldsParent.appendChild(fieldContainer);
            	return; 
            }

            if (field.type === 'custom' && typeof field.render === 'function') {
            	field.render(fieldContainer, currentSettings, getNestedValue); 
            	fieldsParent.appendChild(fieldContainer);
            	return;
            }

            if (field.key === 'tmdb.api_key') {
            	const isOverridden = Boolean(getNestedValue(envOverrides, 'tmdb.api_key'));
            	const tmdbEnabled = getNestedValue(settings, 'tmdb.enabled');

            	let input;
            	if (isOverridden) {
                    input = createInput(
                    	'password',
                    	getNestedValue(settings, 'tmdb.api_key'),
                    	true,
                    	() => {},
                    	''
                    );
                    input.setAttribute('data-field-key', 'tmdb.api_key');
                    const overrideIndicator = document.createElement('div');
                    overrideIndicator.className = 'env-override';
                    overrideIndicator.textContent = 'Set by environment variable';
                    fieldContainer.appendChild(input);
                    fieldContainer.appendChild(overrideIndicator);
            	} else if (tmdbEnabled) {
                    input = createInput(
                    	'password',
                    	getNestedValue(settings, 'tmdb.api_key'),
                    	false,
                    	(value) => handleSettingChange(field.key, value),
                    	'Enter your TMDB API key'
                    );
                    input.setAttribute('data-field-key', 'tmdb.api_key');
                    fieldContainer.appendChild(input);
            	} else {
                    input = createInput(
                    	'text',
                    	'Using built-in API key',
                    	true,
                    	() => {},
                    	''
                    );
                    input.setAttribute('data-field-key', 'tmdb.api_key');
                    fieldContainer.appendChild(input);
            	}
            	fieldsParent.appendChild(fieldContainer);
            	return;
            }

            const prefKey = field.userPref ? field.key.split('.').pop() : null;
            const value = field.key === 'appearance.side_navigation' ? window.cinemaNavigation.enabled
                : window.userPreferences?.[prefKey] ?? getNestedValue(settings, field.key);
            let isOverridden = getNestedValue(envOverrides, field.key);

            const isIntegrationToggle = (
            	field.key === 'trakt.enabled' ||
            	field.key === 'seerr.enabled' ||
            	field.key === 'ombi.enabled'
            );

            const isPlexEnv = Boolean(
            	getNestedValue(envOverrides, 'plex.url') &&
            	getNestedValue(envOverrides, 'plex.token') &&
            	getNestedValue(envOverrides, 'plex.movie_libraries')
            );
            const isJellyfinEnv = Boolean(
            	getNestedValue(envOverrides, 'jellyfin.url') &&
            	getNestedValue(envOverrides, 'jellyfin.api_key') &&
            	getNestedValue(envOverrides, 'jellyfin.user_id')
            );
            const isEmbyEnv = Boolean(
            	getNestedValue(envOverrides, 'emby.url') &&
            	getNestedValue(envOverrides, 'emby.api_key') &&
            	getNestedValue(envOverrides, 'emby.user_id')
            );
            const isAppleTVEnv = getNestedValue(envOverrides, 'clients.apple_tv.id');
            const isSeerrEnv = Boolean(
            	getNestedValue(envOverrides, 'seerr.url') &&
            	getNestedValue(envOverrides, 'seerr.api_key')
            );
            const isOmbiEnv = Boolean(
            	getNestedValue(envOverrides, 'ombi.url') &&
            	getNestedValue(envOverrides, 'ombi.api_key')
            );
            const isTraktEnv = Boolean(
            	getNestedValue(envOverrides, 'trakt.client_id') &&
            	getNestedValue(envOverrides, 'trakt.client_secret') &&
            	getNestedValue(envOverrides, 'trakt.access_token') &&
            	getNestedValue(envOverrides, 'trakt.refresh_token')
            );

            let isEnvEnabled = false;
            const isServiceToggle = field.key === 'plex.enabled' || field.key === 'jellyfin.enabled' || field.key === 'emby.enabled';
            const isClientToggle = field.key === 'clients.apple_tv.enabled';

            if (isServiceToggle || isClientToggle || isIntegrationToggle) {
            	switch (field.key) {
                    case 'plex.enabled':
                    	isOverridden = isPlexEnv;
                    	isEnvEnabled = isPlexEnv;
                    	break;
                    case 'jellyfin.enabled':
                    	isOverridden = isJellyfinEnv;
                    	isEnvEnabled = isJellyfinEnv;
                    	break;
                    case 'emby.enabled':
                    	isOverridden = isEmbyEnv;
                    	isEnvEnabled = isEmbyEnv;
                    	break;
                    case 'clients.apple_tv.enabled':
                    	isOverridden = isAppleTVEnv;
                    	isEnvEnabled = isAppleTVEnv;
                    	break;
                    case 'seerr.enabled':
                    	isOverridden = isSeerrEnv;
                    	isEnvEnabled = isSeerrEnv;
                    	break;
                    case 'ombi.enabled':
                    	isOverridden = isOmbiEnv;
                    	isEnvEnabled = isOmbiEnv;
                    	break;
                    case 'trakt.enabled':
                    	isOverridden = isTraktEnv;
                    	isEnvEnabled = isTraktEnv;
                    	break;
                }
            }

            if (field.type === 'select') {
            	const select = document.createElement('select');
            	select.className = 'setting-input';
            	select.disabled = isOverridden;

            	field.options.forEach(option => {
                    const optionElement = document.createElement('option');
                    optionElement.value = option.value;
                    optionElement.textContent = option.label;
                    if (String(option.value) === String(value)) {
                    	optionElement.selected = true;
                    }
                    select.appendChild(optionElement);
            	});

            	if (!isOverridden) {
                    select.addEventListener('change', async () => {
                        const next = select.value;
                        const saved = await handleSettingChange(field.key, next);
                        if (!saved && select.value === next) select.value = String(getNestedValue(settings, field.key));
                    });
            	}
            	fieldContainer.appendChild(select);
            	if (isOverridden) {
            	       const overrideIndicator = document.createElement('div');
            	       overrideIndicator.className = 'env-override';
            	       overrideIndicator.textContent = 'Set by environment variable';
            	       fieldContainer.appendChild(overrideIndicator);
            	   }
            } else if (field.key === 'trakt.enabled') {
                const currentValue = traktStatus.enabled;
                const toggle = createToggle(
                    currentValue,
                    isOverridden,
                    isEnvEnabled,
                    handleTraktToggleChange
                );
                fieldContainer.classList.add('setting-toggle-row');
                const infoDiv = document.createElement('div');
                infoDiv.className = 'setting-field-info';
                const existingLabel = fieldContainer.querySelector('label');
                const existingDesc = fieldContainer.querySelector('.setting-description');
                if (existingLabel) infoDiv.appendChild(existingLabel);
                if (existingDesc) infoDiv.appendChild(existingDesc);
                const controlDiv = document.createElement('div');
                controlDiv.className = 'setting-toggle-control';
                controlDiv.appendChild(toggle);
                if (isOverridden) {
                    const overrideIndicator = document.createElement('div');
                    overrideIndicator.className = 'env-override';
                    overrideIndicator.textContent = 'Set by environment variable';
                    controlDiv.appendChild(overrideIndicator);
                }
                fieldContainer.appendChild(infoDiv);
                fieldContainer.appendChild(controlDiv);
            } else if (field.type === 'switch') {
                const onSwitchChange = async (checked) => {
                    if (field.key === 'appearance.side_navigation') {
                        window.cinemaNavigation.enabled = checked;
                        return true;
                    }
                    if (field.userPref) return saveUserPreference(prefKey, checked);
                    if (!await handleSettingChange(field.key, checked)) return false;
                    if (isServiceToggle) {
                        const sectionEl = fieldContainer.closest('.settings-section');
                        const badge = sectionEl && sectionEl.querySelector('.section-status-badge');
                        if (badge) {
                            badge.className = `section-status-badge ${checked ? 'badge-active' : 'badge-inactive'}`;
                            badge.textContent = checked ? 'Active' : 'Inactive';
                        }
                    }
                };
                const toggle = createToggle(
                    value,
                    isOverridden,
                    isEnvEnabled,
                    onSwitchChange
                );
                fieldContainer.classList.add('setting-toggle-row');
                const infoDiv = document.createElement('div');
                infoDiv.className = 'setting-field-info';
                const existingLabel = fieldContainer.querySelector('label');
                const existingDesc = fieldContainer.querySelector('.setting-description');
                if (existingLabel) infoDiv.appendChild(existingLabel);
                if (existingDesc) infoDiv.appendChild(existingDesc);
                const controlDiv = document.createElement('div');
                controlDiv.className = 'setting-toggle-control';
                controlDiv.appendChild(toggle);
                if (isOverridden) {
                    const overrideIndicator = document.createElement('div');
                    overrideIndicator.className = 'env-override';
                    overrideIndicator.textContent = 'Set by environment variable';
                    controlDiv.appendChild(overrideIndicator);
                }
                fieldContainer.appendChild(infoDiv);
                fieldContainer.appendChild(controlDiv);
            } else {
                let inputType = (field.type === 'password') ? 'password' : 'text';
                const input = createInput(
                    inputType,
                    value,
                    isOverridden,
                    (value) => handleSettingChange(field.key, value),
                    field.placeholder
                );
                input.setAttribute('data-field-key', field.key);
                if (HEROUI_FIELD_ICONS[field.key]) {
                    const wrapper = document.createElement('div');
                    wrapper.className = 'field-input-wrapper';
                    const prefixIcon = document.createElement('i');
                    prefixIcon.className = `fas ${HEROUI_FIELD_ICONS[field.key]} field-prefix-icon`;
                    wrapper.appendChild(prefixIcon);
                    wrapper.appendChild(input);
                    fieldContainer.appendChild(wrapper);
                } else {
                    fieldContainer.appendChild(input);
                }
                if (isOverridden) {
                    const overrideIndicator = document.createElement('div');
                    overrideIndicator.className = 'env-override';
                    overrideIndicator.textContent = 'Set by environment variable';
                    fieldContainer.appendChild(overrideIndicator);
                }
            }
 
            fieldsParent.appendChild(fieldContainer);
    	});

        // Link both standard and custom controls to their visible labels.
        for (const [index, control] of section.querySelectorAll('input, select, [role="switch"]').entries()) {
            const field = control.closest('.setting-field');
            if (!field || control.labels?.length || control.hasAttribute('aria-label')) continue;
            const label = control.previousElementSibling?.matches('label')
                ? control.previousElementSibling : field.querySelector('label');
            if (!label || label.htmlFor) continue;
            if (!control.id) control.id = `setting-${field.dataset.setting}-${index}`;
            label.htmlFor = control.id;
            const description = field.querySelector('.setting-description');
            if (description) {
                description.id = `${control.id}-help`;
                control.setAttribute('aria-describedby', description.id);
            }
        }
        return section;
    }

    const container = document.createElement('div');
    container.className = 'settings-container';

    const header = document.createElement('header');
    header.className = 'settings-header';
    header.innerHTML = `
        <h1>Settings</h1>
        <div class="header-controls">
            <button type="button" id="findSetting" aria-label="Find a setting" aria-haspopup="dialog"
                    aria-controls="settingsSearch" aria-keyshortcuts="/">
                <i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i>
                <span>Find a setting</span><kbd aria-hidden="true">/</kbd>
            </button>
            <div class="dropdown">
                <button type="button" class="donate-button" aria-expanded="false" aria-controls="sponsorLinks">
                    <i class="fa-solid fa-heart" aria-hidden="true"></i> Sponsor
                </button>
                <div class="dropdown-content" id="sponsorLinks">
                    <a href="https://github.com/sponsors/sahara101" target="_blank" rel="noopener noreferrer">
                        <i class="fa-brands fa-github" aria-hidden="true"></i> GitHub
                    </a>
                    <a href="https://ko-fi.com/sahara101/donate" target="_blank" rel="noopener noreferrer">
                        <i class="fa-solid fa-mug-hot" aria-hidden="true"></i> Ko-fi
                    </a>
                </div>
            </div>
            <a href="/" class="back-button" aria-label="Back to Movies">
                <i class="fa-solid fa-arrow-left" aria-hidden="true"></i> <span>Movies</span>
            </a>
        </div>
    `;
    const tabs = document.createElement('nav');
    tabs.className = 'settings-tabs';
    tabs.setAttribute('aria-label', 'Settings');
    const tabDefinitions = [
        { tab: 'media',        icon: 'fa-server',        label: 'Media Servers',  adminOnly: true },
        { tab: 'features',     icon: 'fa-sliders',       label: 'Features' },
        { tab: 'tracking',     icon: 'fa-clock-rotate-left', label: 'Watch Tracking', hint: 'Trakt · SIMKL · Watchlo' },
        { tab: 'requests',     icon: 'fa-ticket',        label: 'Requests', hint: 'Seerr · Ombi', adminOnly: true },
        { tab: 'clients',      icon: 'fa-display',       label: 'Clients' },
        { tab: 'integrations', icon: 'fa-puzzle-piece',  label: 'Integrations' },
        { tab: 'auth',         icon: 'fa-shield-halved', label: 'Authentication', adminOnly: true },
        { tab: 'cache',        icon: 'fa-database',      label: 'Cache', adminOnly: true },
    ];

    const contentContainer = document.createElement('div');
    contentContainer.className = 'settings-content';
    contentContainer.id = 'settingsContent';
    // Narrow covers cannot fit a row of eight category names. Keep the
    // native picker and the full navigation on the same permission list.
    const category = document.createElement('select');
    if (isCinema) {
        const picker = document.createElement('label');
        picker.className = 'settings-category';
        category.id = 'settingsCategory';
        category.setAttribute('aria-label', 'Settings category');
        category.setAttribute('aria-controls', contentContainer.id);
        category.addEventListener('change', () => { location.hash = category.value; });
        picker.innerHTML = '<i aria-hidden="true"></i><i class="fa-solid fa-chevron-down" aria-hidden="true"></i>';
        picker.appendChild(category);
        header.querySelector('.header-controls').before(picker);
    }
    container.append(header, tabs, contentContainer);

    async function checkVersion(manual = false) {
    	try {
            const response = await fetch(`/api/check_version${manual ? '?manual=true' : ''}`);
            if (!response.ok) throw new Error('Unable to check for updates.');
            const data = await response.json();

            if (data.update_available && data.show_popup) {
            	await showUpdateDialog(data);
            } else if (manual) {
            	showSuccess('You are running the latest version!');
            }
    	} catch (error) {
            console.error('Error checking version:', error);
            if (manual) {
            	showError('Failed to check for updates');
            }
    	}
    }

    async function showUpdateDialog(updateInfo) {
    	const { releaseNotes } = await import('/static/js/cinema/notes.js');
    	const dialog = document.createElement('div');
    	dialog.className = 'trakt-confirm-dialog';
    	dialog.innerHTML = `
            <div class="dialog-content">
            	<h3>Update Available!</h3>
            	<p class="version-info">Version ${updateInfo.latest_version} is now available (you have ${updateInfo.current_version})</p>
            	<div class="changelog">
                    <h4>Changelog:</h4>
                    <div class="changelog-content"></div>
            	</div>
            	<div class="dialog-buttons">
                    <button class="cancel-button">Dismiss</button>
                    <a href="${updateInfo.download_url}"
                   	class="submit-button"
                   	target="_blank"
                   	rel="noopener noreferrer">View Release</a>
                </div>
            </div>
    	`;

    	dialog.querySelector('.changelog-content').append(releaseNotes(updateInfo.changelog));
    	document.body.appendChild(dialog);

    	const closeDialog = () => {
            dialog.remove();
            fetch('/api/dismiss_update', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
                body: JSON.stringify({ version: updateInfo.latest_version }),
            }).catch(console.error);
    	};

    	dialog.querySelector('.cancel-button').addEventListener('click', closeDialog);
    	dialog.addEventListener('click', (e) => {
            if (e.target === dialog) closeDialog();
    	});
    }

    function renderVersionCheckButton(container) {
    	const wrapper = document.createElement('div');
    	wrapper.className = 'version-check-wrapper';

    	const button = document.createElement('button');
    	button.className = 'discover-button';
    	button.innerHTML = '<i class="fa-solid fa-rotate"></i> Check for Updates';

    	button.addEventListener('click', async () => {
            button.disabled = true;
            button.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Checking...';

            try {
            	await checkVersion(true);  
            } finally {
            	button.disabled = false;
            	button.innerHTML = '<i class="fa-solid fa-rotate"></i> Check for Updates';
            }
    	});

    	wrapper.appendChild(button);
    	container.appendChild(wrapper);
    }

    document.addEventListener('DOMContentLoaded', () => {
    	setTimeout(() => {
            checkVersion(false);  
    	}, 2000);  
    });

    const sections = {
        media: {
            title: 'Media Servers',
            sections: [
                {
                    title: 'Plex Configuration',
                    fields: [
                        { key: 'plex.enabled', label: 'Enable Plex', type: 'switch' },
                        { key: 'plex.url', label: 'Plex URL', type: 'text', placeholder: 'http://localhost:32400' },
			{
            		    key: 'plex.token_config',
                        label: 'Plex Token', keywords: 'sign in authentication connect',
            		    type: 'custom',
            		    render: renderPlexTokenConfig
        		},
			{
            		    key: 'plex.libraries_config',
            		    label: 'Movie Libraries',
            		    type: 'custom',
            		    render: renderPlexLibrariesConfig
        		},
                        { key: 'plex.watch_together_enabled', label: 'Watch Together', type: 'switch' },
                    ]
                },
                {
                    title: 'Jellyfin Configuration',
                    fields: [
                        { key: 'jellyfin.enabled', label: 'Enable Jellyfin', type: 'switch' },
                        { key: 'jellyfin.url', label: 'Jellyfin URL', type: 'text', placeholder: 'http://localhost:8096' },
			{
            		    key: 'jellyfin.auth_config',
            		    label: 'Authentication',
            		    type: 'custom',
            		    render: renderJellyfinAuthConfig
        		}
                    ]
                },
		{
                    title: 'Emby Configuration',
                    fields: [
                        { key: 'emby.enabled', label: 'Enable Emby', type: 'switch' },
                        { key: 'emby.url', label: 'Emby URL', type: 'text', placeholder: 'http://localhost:8096' },
                        {
                            key: 'emby.auth_config',
                            label: 'Authentication',
                            type: 'custom',
                            render: renderEmbyAuthConfig
                        }
                    ]
                }
           ]
        },
        clients: {
            title: 'Client Devices',
            fields: [
                { key: 'clients.apple_tv.enabled', label: 'Enable Apple TV', type: 'switch', adminOnly: true },
                {
                    key: 'clients.apple_tv.configuration', adminOnly: true, keywords: '4K pairing PIN IP address',
                    label: 'Apple TV Configuration',
                    type: 'custom',
                    render: renderAppleTVConfig
                },
		{
            	    key: 'clients.tvs.configuration',
                    label: 'Smart TVs', keywords: 'devices blacklist Samsung LG Android',
            	    type: 'custom',
            	    render: renderSmartTVSection
        	}
            ]
        },
        features: {
            title: 'Features',
            sections: [
                {
                    title: 'General Features',
                    fields: [
                        { key: 'features.use_links',        label: 'Enable Links',        type: 'switch', group: 'Interface', adminOnly: true, description: "Show external links (e.g., IMDb, TMDB) buttons." },
                        { key: 'features.use_filter',       label: 'Enable Filters',      type: 'switch', group: 'Interface', adminOnly: true, description: "Show filter button." },
                        { key: 'features.use_grid_view',    label: 'Enable Grid View',    type: 'switch', group: 'Interface', adminOnly: true, description: "Show Random grid in Cinema and Grid View in Modern. Shuffle a screen of posters by genre, year or rating." },
                        { key: 'features.use_watch_button', label: 'Enable Watch Button', type: 'switch', group: 'Interface', adminOnly: true, description: "Display a 'Watch Now' button to directly play movies (if supported by the client)." },
                        { key: 'features.use_next_button',  label: 'Enable Next Button',  type: 'switch', group: 'Interface', adminOnly: true, description: "Show a 'Next Movie' button to quickly get another random movie." },
                        { key: 'appearance.theme', label: 'Theme', type: 'custom', group: 'Display', render: renderThemeOptions,
                            keywords: 'cinema modern heroui hero ui original glass aurora appearance view',
                            description: 'Choose Cinema or Modern (HeroUI). Switching reloads the page.' },
                        ...(isCinema && window.cinemaNavigation && document.documentElement.hasAttribute('data-standalone') ? [{
                            key: 'appearance.side_navigation', label: 'Side navigation', type: 'switch', group: 'Display',
                            keywords: 'iPhone Duo rail tabs toolbar horizontal vertical fold',
                            description: 'Move the tabs to the side in folded portrait and unfolded landscape. Turn off to keep horizontal bars on this device.',
                        }] : []),
                        ...(isCinema ? [{ key: 'features.movie_backdrop', label: 'Movie backdrop', type: 'custom', group: 'Display',
                            render: renderBackdropOptions, keywords: 'cinema background original soft glow faded washed out blur',
                            description: 'Choose how artwork looks on Discover.' },
                        { key: 'features.show_pick_wheel', label: 'Poster Wheel', type: 'switch', group: 'Display', userPref: true,
                            keywords: 'spin roulette animation shuffle pick motion',
                            description: 'Spin a wheel of posters before each pick. Click it or press a key to skip. It stays off on devices set to reduce motion.' },
                        { key: 'features.pick_wheel_sound', label: 'Wheel Sound', type: 'switch', group: 'Display', userPref: true,
                            keywords: 'poster roulette click tick audio noise mute',
                            description: 'Hear a tick as each poster passes the pointer.' }] : []),
                        { key: 'features.show_now_watching_card', label: 'Now Watching Card', type: 'switch', group: 'Display', userPref: true, keywords: 'now playing progress', description: 'Show your movie while it plays or is paused. Poster users are set separately.' },
                        { key: 'features.mobile_truncation',    label: 'Mobile Description Truncation', type: 'switch', group: 'Display', userPref: true, description: "Shorten long movie descriptions on mobile devices for better readability." },
                        { key: 'features.enable_movie_logos',   label: 'Movie Title Logos',             type: 'switch', group: 'Display', userPref: true, description: "Display movie title logos." },
                        { key: 'features.login_backdrop.enabled', label: 'Login Page Backdrops',        type: 'switch', group: 'Display', adminOnly: true, description: 'Display fullscreen random movie backdrops on the login page.' },
                        {
                            key: 'features.homepage_mode',
                            label: 'Homepage Mode',
                            type: 'switch',
                            group: 'Display',
                            adminOnly: true,
                            description: 'Show a random movie and its full description on the home page for everyone. The read-only <a href="https://gethomepage.dev" target="_blank" rel="noopener noreferrer">Homepage</a> widget always uses Modern (HeroUI). <a href="/?preview=homepage" target="_blank" rel="noopener">Preview widget <i class="fa-solid fa-arrow-up-right-from-square" aria-hidden="true"></i></a>'
                        },
                        {
                            key: 'features.load_movie_on_start',
                            label: 'Load Movie on Page Start',
                            type: 'switch',
                            group: 'Startup',
                            userPref: true,
                            description: 'Automatically pick a movie when you open the app. ' +
                                (isCinema ? '' : 'On phones, Modern always does. ') + 'Homepage Mode always loads one.'
                        }
                    ]
                },
                {
                    title: 'Poster Settings', adminOnly: true,
                    fields: [
			{
            		    key: 'features.poster_mode',
            		    label: 'Default Poster Mode',
            		    type: 'select',
            		    options: [
                		{ value: 'default', label: 'Static Default Poster' },
                		{ value: 'screensaver', label: 'Movie Poster Screensaver' }
            		    ],
            		    description: 'Choose between showing a static default poster or cycling through your movie posters'
        		},
        		{
            		    key: 'features.poster_cinema_overlay',
            		    label: 'Screensaver Movie Details',
            		    type: 'select',
            		    options: [
                		{ value: 'true', label: 'Enabled' },
                		{ value: 'false', label: 'Disabled' }
            		    ],
            		    description: 'Show director, tagline, cast and technical info around the poster in screensaver mode'
        		},
        		{
            		    key: 'features.screensaver_interval',
            		    label: 'Screensaver Interval',
            		    type: 'select',
            		    options: [
                		{ value: '60', label: '1 minute' },
                		{ value: '300', label: '5 minutes' },
                		{ value: '600', label: '10 minutes' },
                		{ value: '900', label: '15 minutes' },
                		{ value: '1800', label: '30 minutes' },
                		{ value: '3600', label: '1 hour' }
            		    ],
            		    description: 'How often the screensaver should change posters'
        		},
			{
                    	    key: 'features.timezone',
                    	    label: 'Timezone',
                    	    type: 'custom',
                    	    render: renderTimezoneFieldWithButton
                	},
                        { key: 'features.default_poster_text', label: 'Default Poster Text', type: 'text' },
			{
            		    key: 'features.poster_users.plex',
            		    label: 'Plex Poster Users',
            		    type: 'custom',
            		    render: renderPlexUserSelector
        		},
        		{
            		    key: 'features.poster_users.jellyfin',
            		    label: 'Jellyfin Poster Users',
            		    type: 'custom',
            		    render: renderJellyfinUserSelector
        		},
			{
    			    key: 'features.poster_users.emby',
    			    label: 'Emby Poster Users',
    			    type: 'custom',
    			    render: renderEmbyUserSelector
			},
			{
            		    key: 'features.poster_display.mode',
            		    label: 'Movie Playback Poster Priority',
            		    type: 'select',
            		    options: [
                		{value: 'first_active', label: 'First Active User Takes Priority' },
                		{ value: 'preferred_user', label: 'Preferred User Takes Priority' }
            		    ],
            		    description: 'Choose how to handle multiple authorized users playing movies at the same time'
        		},
        		{
            		    key: 'features.poster_display.preferred_user',
            		    label: 'Preferred User',
            		    type: 'custom',
            		    render: renderPreferredUserSelector
        		}

                    ]
                }
            ]
        },
        integrations: {
            title: 'Integrations',
            sections: [
                {
                    title: 'System', adminOnly: true,
                    fields: [
                        {
                            key: 'version_check',
                            label: 'Version Check',
                            type: 'custom',
                            render: renderVersionCheckButton
                        }
                    ]
                },
                {
                    title: 'Watch Tracking', view: 'tracking',
                    fields: [
                        {
                            key: 'tracking.provider',
                            label: 'Tracking Provider', keywords: 'Trakt SIMKL Watchlo PIN device code API token watched history',
                            description: 'Choose Trakt, SIMKL or Watchlo to sync your watch history. Only one provider is active at a time.',
                            type: 'custom',
                            render: renderTrackingProvider
                        },
                        {
                            key: 'tracking.connection',
                            label: 'Account Connection',
                            type: 'custom',
                            render: renderTrackingConnection
                        }
                    ]
                },
                {
                    title: 'TMDB', adminOnly: true,
                    fields: [
                        { key: 'tmdb.enabled', label: 'Use Custom TMDB API Key', type: 'switch', description: 'Override the built-in TMDB API key with your own.' },
                        { key: 'tmdb.api_key', label: 'TMDB API Key (Optional)', type: 'dynamic', placeholder: 'Using built-in API key' }
                    ]
                },
                {
                    title: 'Seerr', view: 'requests', adminOnly: true,
                    fields: [
                        { key: 'seerr.enabled', label: 'Enable Seerr', keywords: 'Jellyseerr Overseerr', type: 'switch', description: 'Connect to Jellyseerr or Overseerr to allow movie requests.' },
                        { key: 'seerr.url', label: 'Seerr URL', type: 'text', placeholder: 'http://localhost:5055' },
                        { key: 'seerr.api_key', label: 'API Key', type: 'password' }
                    ]
                },
                {
                    title: 'Ombi', view: 'requests', adminOnly: true,
                    fields: [
                        { key: 'ombi.enabled', label: 'Enable Ombi', type: 'switch', description: 'Connect to Ombi to allow movie requests.' },
                        { key: 'ombi.url', label: 'Ombi URL', type: 'text', placeholder: 'http://localhost:5000' },
                        { key: 'ombi.api_key', label: 'API Key', type: 'password' }
                    ]
                },
                {
                    title: 'Request Services', view: 'requests', adminOnly: true,
                    fields: [
                        {
                            key: 'request_services.default',
                            label: 'Global Default Service', keywords: 'request routing',
                            type: 'select',
                            options: [
                                { value: 'auto', label: 'Automatic' },
                                { value: 'seerr', label: 'Seerr' },
                                { value: 'ombi', label: 'Ombi' }
                            ],
                            description: 'The default request service to use when none is specified'
                        },
                        {
                            key: 'request_services.plex_override',
                            label: 'Plex Service Override',
                            type: 'select',
                            options: [
                                { value: 'auto', label: 'Use Default' },
                                { value: 'seerr', label: 'Seerr' },
                                { value: 'ombi', label: 'Ombi' }
                            ]
                        },
                        {
                            key: 'request_services.jellyfin_override',
                            label: 'Jellyfin Service Override',
                            type: 'select',
                            options: [
                                { value: 'auto', label: 'Use Default' },
                                { value: 'seerr', label: 'Seerr' },
                                { value: 'ombi', label: 'Ombi' }
                            ]
                        },
                        {
                            key: 'request_services.emby_override',
                            label: 'Emby Service Override',
                            type: 'select',
                            options: [
                                { value: 'auto', label: 'Use Default' },
                                { value: 'seerr', label: 'Seerr' },
                                { value: 'ombi', label: 'Ombi' }
                            ]
                        }
                    ]
                }
            ]
        },
	auth: {
            title: 'Authentication',
            sections: [
            	{
                    title: 'Authentication Settings',
                    fields: [
                    	{ key: 'auth.enabled', label: 'Enable Authentication', type: 'switch',
                          description: 'When enabled, users will be required to log in to access Movie Roulette' },
                        {
                            key: 'auth.session_lifetime',
                            label: 'Session Lifetime',
                            type: 'select',
                            options: [
                                { value: '86400', label: '1 Day' },
                                { value: '604800', label: '7 Days' },
                                { value: '2592000', label: '30 Days' },
                                { value: '7776000', label: '90 Days' },
                                { value: '31536000', label: '1 Year' }
                            ],
                            description: 'Duration a standard username/password login session remains valid. Does not affect Plex/Jellyfin/Emby logins.'
                        },
                    	{
                    	       key: 'user_management',
                               label: 'User Management', keywords: 'managed users password reset',
                    	       type: 'custom',
                    	       render: renderUserManagement
                    	},
                        { key: 'auth.passkey_enabled', label: 'Enable Passkey Authentication', type: 'switch', description: 'Allow users to log in with device-bound passkeys (e.g., fingerprint, security key) instead of passwords. Requires HTTPS unless RP ID is localhost.' },
                        { key: 'auth.relying_party_id', label: 'Passkey Relying Party ID', type: 'text', placeholder: 'e.g., yourdomain.com or localhost', description: 'The domain identifier for passkey operations. Must match your site\'s domain. For local testing, often "localhost".' },
                        { key: 'auth.relying_party_origin', label: 'Passkey Relying Party Origin', type: 'text', placeholder: 'e.g., https://roulette.yourdomain.com', description: 'The full base URL (including https://) where users access Movie Roulette. This must exactly match the browser\'s address bar for passkeys to work.' },

                        {
                            key: 'passkey_management',
                            label: 'Manage Your Passkeys',
                            type: 'custom',
                            render: function(container, settings, getNestedValue) {
                                const authEnabled = getNestedValue(settings, 'auth.enabled');
                                if (!authEnabled) {
                                    const notice = document.createElement('div');
                                    notice.className = 'setting-description';
                                    notice.innerHTML = '<i class="fa-solid fa-info-circle"></i> Please enable Authentication to manage passkeys.';
                                    container.appendChild(notice);
                                } else {
                                    if (typeof renderPasskeyManagementSection === 'function') {
                                        renderPasskeyManagementSection(container, settings, getNestedValue);
                                    } else {
                                        console.error("renderPasskeyManagementSection is not defined or accessible.");
                                        const errorNotice = document.createElement('div');
                                        errorNotice.className = 'error-message';
                                        errorNotice.textContent = 'Error: Passkey management UI could not be loaded.';
                                        container.appendChild(errorNotice);
                                    }
                                }
                            }
                        },
                    ]
            	}
            ]
    	},
        cache: {
            title: 'Cache Management',
            sections: [
                {
                    title: 'Cache Management',
                    fields: [
                        {
                            key: 'cache_management',
                            label: '',
                            type: 'custom',
                            render: renderCacheAdmin
                        }
                    ]
                }
            ]
        }
    };

    function renderAppleTVConfig(container) {
        const configured = getNestedValue(currentSettings, 'clients.apple_tv') || {};
        const controlled = !!getNestedValue(currentOverrides, 'clients.apple_tv.id');
        const wrapper = document.createElement('div');
        wrapper.className = 'appletv-setup-wrapper';
        container.appendChild(wrapper);

        async function apple(path, body, signal) {
            const options = {signal, headers: {Accept: 'application/json'}};
            if (body !== undefined) {
                options.method = 'POST';
                options.headers['Content-Type'] = 'application/json';
                options.headers['X-CSRFToken'] = getCsrfToken();
                options.body = JSON.stringify(body);
            }
            const response = await fetch('/api/appletv/' + path, options);
            const data = await response.json().catch(() => null);
            if (!response.ok || !data || data.status === 'error') {
                throw new Error(data?.message || data?.error || 'Could not reach Apple TV settings. Try again.');
            }
            return data;
        }

        if (controlled) {
            const notice = document.createElement('div');
            notice.className = 'env-override';
            notice.textContent = 'Set by environment variable';
            wrapper.appendChild(notice);
        } else {
            const button = document.createElement('button');
            button.className = 'discover-button';
            button.innerHTML = '<i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i> Configure Apple TV';
            button.addEventListener('click', openDialog);
            wrapper.appendChild(button);
        }

        if (configured.id) {
            const entry = document.createElement('div');
            entry.className = 'tv-entry apple-tv-entry';
            entry.innerHTML = '<div class="apple-tv-current"><div class="tv-name"></div><div class="setting-description"></div></div>';
            entry.querySelector('.tv-name').textContent = configured.name || 'Apple TV';
            wrapper.appendChild(entry);
            const status = entry.querySelector('.setting-description');
            const details = [configured.model, configured.address].filter(Boolean);
            status.textContent = details.join(' · ');
            apple('check_credentials', {device_id: configured.id}).then(result => {
                status.textContent = [...details, result.has_credentials ? 'Paired' : 'Pairing needed'].join(' · ');
            }).catch(() => { status.textContent = 'Could not verify the current pairing.'; });

            const actions = document.createElement('div');
            actions.className = 'tv-actions';
            const addAction = (label, icon, kind, open) => {
                const action = document.createElement('button');
                action.type = 'button';
                action.className = 'tv-action ' + kind;
                action.innerHTML = `<i class="fa-solid ${icon}" aria-hidden="true"></i> ${label}`;
                action.addEventListener('click', open);
                actions.appendChild(action);
            };
            addAction('Rename', 'fa-edit', 'edit', openRename);
            if (!controlled) addAction('Delete', 'fa-trash', 'delete', openDelete);
            entry.appendChild(actions);
        }

        function openChange(heading, body, label, done, action) {
            const dialog = document.createElement('dialog');
            dialog.className = 'apple-tv-panel';
            dialog.setAttribute('aria-labelledby', 'appleTVTitle');
            dialog.innerHTML = `
                <form>
                    <h2 id="appleTVTitle">${heading}</h2>
                    ${body}
                    <p role="alert"></p>
                    <div class="apple-tv-actions">
                        <button type="button" class="apple-tv-cancel">Cancel</button>
                        <button type="submit" class="apple-tv-primary">${label}</button>
                    </div>
                </form>`;
            const submit = dialog.querySelector('[type=submit]');
            const error = dialog.querySelector('[role=alert]');
            dialog.querySelector('.apple-tv-cancel').addEventListener('click', () => dialog.close());
            dialog.addEventListener('close', () => dialog.remove());
            dialog.querySelector('form').addEventListener('submit', async event => {
                event.preventDefault();
                submit.disabled = true;
                error.textContent = '';
                try {
                    await action();
                    dialog.close();
                    loadTabContent('clients');
                    showSuccess(done);
                } catch (issue) {
                    error.textContent = issue.message;
                    submit.disabled = false;
                }
            });
            document.body.appendChild(dialog);
            dialog.showModal();
            return dialog;
        }

        function openRename() {
            const dialog = openChange('Rename Apple TV', `
                <label for="appleTVName">Name</label>
                <input type="text" class="setting-input" id="appleTVName" maxlength="64" autocomplete="off" required>
                <p>Shown when you choose where to play a movie. The name on the TV itself stays the same.</p>`,
            'Save', 'Apple TV renamed', async () => {
                const name = input.value.trim();
                if (!name) throw new Error('Enter a name.');
                if (!await handleSettingChange('clients.apple_tv.name', name, true)) {
                    throw new Error('The name could not be saved. Try again.');
                }
            });
            const input = dialog.querySelector('#appleTVName');
            input.value = configured.name || 'Apple TV';
            input.select();
        }

        function openDelete() {
            const dialog = openChange('Delete Apple TV', '<p></p>', 'Delete', 'Apple TV deleted', async () => {
                await apple('forget/' + encodeURIComponent(configured.id), {});
                const removed = {id: '', name: '', address: '', model: '', enabled: false};
                if (!await handleSettingChange('clients.apple_tv', removed, true)) {
                    throw new Error('The pairing was removed, but the settings could not be saved. Try again.');
                }
            });
            dialog.querySelector('p').textContent = `Delete ${configured.name || 'this Apple TV'} and its pairing? ` +
                'You need a new PIN to add it again.';
        }

        function openDialog() {
            const dialog = document.createElement('dialog');
            dialog.className = 'apple-tv-panel';
            dialog.setAttribute('aria-labelledby', 'appleTVTitle');
            dialog.innerHTML = `
                <form>
                    <h2 id="appleTVTitle"><i class="fa-brands fa-apple" aria-hidden="true"></i> Configure Apple TV</h2>
                    <section class="apple-tv-discovery">
                        <div class="apple-tv-heading">
                            <h3>Nearby Apple TVs</h3>
                            <button type="button" class="apple-tv-rescan">Scan again</button>
                        </div>
                        <p role="status"></p>
                        <div class="apple-tv-devices"></div>
                        <label for="manual-address">Apple TV IP address</label>
                        <input type="text" class="setting-input" id="manual-address" autocomplete="off" inputmode="decimal"
                               placeholder="192.168.1.25" aria-describedby="appleTVHelp">
                        <p id="appleTVHelp">Find it on your Apple TV under Settings → Network. You can pair by IP alone if automatic discovery is blocked.</p>
                        <label for="manual-id">Device ID <span>(optional)</span></label>
                        <input type="text" class="setting-input" id="manual-id" maxlength="128" autocomplete="off"
                               placeholder="Or enter a known device ID">
                    </section>
                    <section class="apple-tv-pin" hidden>
                        <label for="appleTVPin">Enter the PIN on your Apple TV</label>
                        <input type="text" id="appleTVPin" class="setting-input pin-code" inputmode="numeric"
                               autocomplete="one-time-code" maxlength="4" placeholder="0000">
                    </section>
                    <p role="alert"></p>
                    <div class="apple-tv-actions">
                        <button type="button" class="apple-tv-cancel">Cancel</button>
                        <button type="submit" class="apple-tv-primary" disabled>Start pairing</button>
                    </div>
                </form>`;
            document.body.appendChild(dialog);
            const find = selector => dialog.querySelector(selector);
            const form = find('form');
            const title = find('#appleTVTitle');
            const discover = find('.apple-tv-discovery');
            const pinSection = find('.apple-tv-pin');
            const pin = find('#appleTVPin');
            const address = find('#manual-address');
            const id = find('#manual-id');
            const results = find('.apple-tv-devices');
            const status = find('[role=status]');
            const error = find('[role=alert]');
            const cancel = find('.apple-tv-cancel');
            const submit = find('[type=submit]');
            const retry = find('.apple-tv-rescan');
            let selected;
            let scan;
            let step = 'discover';
            let busy = false;

            function update() {
                const ready = step === 'discover' ? !!(id.value.trim() || address.value.trim())
                    : step === 'pin' ? pin.value.length === 4 : true;
                submit.disabled = busy || !ready;
                submit.textContent = step === 'discover' ? (busy ? 'Connecting…' : 'Start pairing')
                    : step === 'pin' ? (busy ? 'Pairing…' : 'Submit PIN') : (busy ? 'Saving…' : 'Save settings');
                cancel.disabled = busy && step !== 'discover';
                id.disabled = address.disabled = pin.disabled = busy;
                retry.disabled = busy || !!scan;
                results.querySelectorAll('button').forEach(button => { button.disabled = busy; });
            }

            function choose(device) {
                selected = device;
                id.value = device.identifier;
                address.value = device.address || '';
                for (const button of results.children) {
                    button.setAttribute('aria-pressed', String(button.dataset.id === device.identifier));
                }
                error.textContent = '';
                update();
            }

            async function scanNearby() {
                const task = new AbortController();
                scan = task;
                status.textContent = 'Looking for Apple TVs…';
                error.textContent = '';
                results.replaceChildren();
                update();
                try {
                    const {devices} = await apple('scan', undefined, task.signal);
                    if (task.signal.aborted) return;
                    status.textContent = devices.length ? 'Select a device below or enter its address.' :
                        'No Apple TVs found. Wake your Apple TV and scan again, or pair by IP.';
                    for (const device of devices) {
                        const row = document.createElement('button');
                        row.type = 'button';
                        row.dataset.id = device.identifier;
                        row.setAttribute('aria-pressed', String(selected?.identifier === device.identifier));
                        const name = document.createElement('strong');
                        name.textContent = device.name;
                        const info = document.createElement('span');
                        info.textContent = [device.model, device.address].filter(Boolean).join(' · ');
                        row.append(name, info);
                        row.addEventListener('click', () => choose(device));
                        results.appendChild(row);
                    }
                } catch (issue) {
                    if (!task.signal.aborted) status.textContent = issue.message;
                } finally {
                    if (scan === task) scan = null;
                    update();
                }
            }

            function cancelPairing(deviceId) {
                apple('cancel/' + encodeURIComponent(deviceId), {}).catch(() => {
                    showError('Pairing will expire automatically in two minutes.');
                });
            }

            async function begin() {
                scan?.abort();
                let identifier = id.value.trim();
                const host = address.value.trim();
                if (!identifier) {
                    status.textContent = 'Checking this address…';
                    const {devices} = await apple('scan', {address: host});
                    if (!dialog.open) return;
                    if (devices.length !== 1) throw new Error('No Apple TV replied at that address. Check the IP and wake your Apple TV.');
                    choose(devices[0]);
                    identifier = selected.identifier;
                }
                selected = {identifier, address: host, name: selected?.name || 'Apple TV', model: selected?.model || ''};
                status.textContent = 'Waiting for an Apple TV PIN…';
                const answer = await apple('pair/' + encodeURIComponent(identifier), {address: host});
                if (answer.status !== 'awaiting_pin') throw new Error('Could not start pairing. Please try again.');
                if (!dialog.open) return cancelPairing(identifier);
                step = 'pin';
                title.textContent = selected.name;
                discover.hidden = true;
                pinSection.hidden = false;
            }

            async function save() {
                step = 'save';
                pinSection.hidden = true;
                update();
                const saved = await handleSettingChange('clients.apple_tv', {
                    id: selected.identifier, name: selected.name, address: selected.address,
                    model: selected.model, enabled: true
                }, true);
                if (!saved) throw new Error('Paired, but the settings could not be saved. Try saving again.');
                dialog.close();
                loadTabContent('clients');
                showSuccess('Apple TV paired');
            }

            form.addEventListener('submit', async event => {
                event.preventDefault();
                if (submit.disabled || busy) return;
                busy = true;
                error.textContent = '';
                update();
                try {
                    if (step === 'discover') return await begin();
                    if (step === 'pin') {
                        const answer = await apple('pin/' + encodeURIComponent(selected.identifier), {pin: pin.value});
                        if (answer.status !== 'success') throw new Error('Pairing failed. Start again for a new PIN.');
                    }
                    await save();
                } catch (issue) {
                    if (step === 'pin') {
                        step = 'discover';
                        discover.hidden = false;
                        pinSection.hidden = true;
                        title.textContent = 'Configure Apple TV';
                    }
                    status.textContent = '';
                    error.textContent = issue.message;
                } finally {
                    busy = false;
                    pin.value = '';
                    update();
                    if (step === 'pin') pin.focus();
                }
            });

            for (const field of [id, address]) {
                field.addEventListener('input', () => {
                    if (selected && field === address) id.value = '';
                    selected = null;
                    for (const button of results.children) button.setAttribute('aria-pressed', 'false');
                    error.textContent = '';
                    update();
                });
            }
            pin.addEventListener('input', () => {
                pin.value = pin.value.replace(/\D/g, '');
                update();
            });
            retry.addEventListener('click', scanNearby);
            cancel.addEventListener('click', () => dialog.close());
            dialog.addEventListener('cancel', event => { if (cancel.disabled) event.preventDefault(); });
            dialog.addEventListener('close', () => {
                scan?.abort();
                if (step === 'pin') cancelPairing(selected.identifier);
                dialog.remove();
            });
            scanNearby();
            dialog.showModal();
            address.focus({preventScroll: true});
        }
    }

    function renderThemeOptions(container) {
        const group = document.createElement('div');
        group.className = 'theme-options';
        group.setAttribute('role', 'group');
        group.setAttribute('aria-label', 'Theme');
        const current = isCinema ? 'cinema' : 'modern';
        for (const [value, name, icon] of [['cinema', 'Cinema', 'film'], ['modern', 'Modern', 'layer-group']]) {
            const button = document.createElement('button');
            button.type = 'button';
            button.dataset.changeView = value;
            button.setAttribute('aria-pressed', String(current === value));
            const glyph = document.createElement('i');
            glyph.className = 'fa-solid fa-' + icon;
            glyph.setAttribute('aria-hidden', 'true');
            button.append(glyph, name);
            group.appendChild(button);
        }
        const error = document.createElement('div');
        error.id = 'themeError';
        error.setAttribute('role', 'alert');
        container.append(group, error);
        try {
            if (sessionStorage.getItem('focusMovieTheme') === current) {
                sessionStorage.removeItem('focusMovieTheme');
                requestAnimationFrame(() => group.querySelector('[aria-pressed="true"]').focus());
            }
        } catch {}
    }

    function renderBackdropOptions(container) {
        const group = document.createElement('div');
        group.className = 'backdrop-options';
        group.setAttribute('role', 'radiogroup');
        group.setAttribute('aria-label', 'Movie backdrop');
        let stored = document.documentElement.dataset.movieBackdrop;
        let saving = Promise.resolve();
        for (const [value, name] of [['cinema', 'Cinema'], ['faded', 'Faded'], ['glow', 'Soft glow']]) {
            const label = document.createElement('label');
            label.className = 'backdrop-choice';
            const radio = document.createElement('input');
            radio.type = 'radio';
            radio.name = 'movieBackdrop';
            radio.value = value;
            radio.checked = value === stored;
            radio.addEventListener('change', () => {
                applyMovieBackdrop(value);
                saving = saving.then(async () => {
                    if (!radio.checked) return;
                    if (await saveUserPreference('movie_backdrop', value)) stored = value;
                    else if (radio.checked) applyMovieBackdrop(stored);
                });
            });
            const preview = document.createElement('span');
            preview.className = 'backdrop-preview';
            preview.setAttribute('aria-hidden', 'true');
            label.append(radio, preview, name);
            group.appendChild(label);
        }
        container.appendChild(group);
    }

    function renderSmartTVSection(container) {
    	const wrapper = document.createElement('div');
    	wrapper.className = 'smart-tv-section';

    	const buttonContainer = document.createElement('div');
    	buttonContainer.className = 'tv-controls';

    	const addButton = document.createElement('button');
    	addButton.className = 'discover-button add-tv-button';
    	addButton.innerHTML = '<i class="fa-solid fa-plus"></i> Add TV';
    	addButton.addEventListener('click', () => showAddTVDialog());

    	const manageBlacklistButton = document.createElement('button');
    	manageBlacklistButton.className = 'discover-button manage-blacklist-button';
    	manageBlacklistButton.innerHTML = '<i class="fa-solid fa-ban"></i> Manage Blacklist';
    	manageBlacklistButton.addEventListener('click', showBlacklistDialog);

    	const tvs = getNestedValue(currentSettings, 'clients.tvs.instances') || {};
    	const envControlledTVs = Object.entries(tvs)
            .filter(([id, _]) => Boolean(getNestedValue(currentOverrides, `clients.tvs.instances.${id}`)));

    	if (envControlledTVs.length > 0) {
            const overrideIndicator = document.createElement('div');
            overrideIndicator.className = 'env-override';
            overrideIndicator.textContent = 'Some TVs are configured by environment variables';
            wrapper.appendChild(overrideIndicator);
    	}

    	buttonContainer.appendChild(addButton);
    	buttonContainer.appendChild(manageBlacklistButton);

    	const tvList = document.createElement('div');
    	tvList.className = 'tv-list';

    	refreshTVList(tvList);

    	wrapper.appendChild(buttonContainer);
    	wrapper.appendChild(tvList);
    	container.appendChild(wrapper);
    }

    function showBlacklistDialog() {
    	console.log("Opening blacklist dialog");
	console.log("Current settings:", currentSettings);
    	let blacklistedMacs = getNestedValue(currentSettings, 'clients.tvs.blacklist.mac_addresses');
    	console.log("Retrieved blacklisted MACs:", blacklistedMacs);

	if (typeof blacklistedMacs === 'string') {
            blacklistedMacs = [blacklistedMacs];
    	}

	blacklistedMacs = Array.isArray(blacklistedMacs) ? blacklistedMacs.filter(mac => mac) : [];
    	console.log("Filtered MACs:", blacklistedMacs);

    	const dialog = document.createElement('div');
    	dialog.className = 'trakt-confirm-dialog';

    	const envControlledMacs = Object.entries(currentSettings.clients.tvs.instances || {})
            .filter(([id, _]) => Boolean(getNestedValue(currentOverrides, `clients.tvs.instances.${id}`)))
            .map(([_, tv]) => tv.mac.toLowerCase());
    	console.log("ENV controlled MACs:", envControlledMacs);

    	const displayableMacs = blacklistedMacs.filter(mac =>
            !envControlledMacs.includes(mac.toLowerCase())
    	);
    	console.log("Displayable MACs:", displayableMacs);

    	dialog.innerHTML = `
            <div class="dialog-content">
            	<h3>Blacklisted Devices</h3>
            	<div class="blacklist-devices">
                    ${displayableMacs.length > 0
                    	? displayableMacs.map(mac => `
                            <div class="blacklist-item">
                            	<div class="blacklist-mac">${mac}</div>
                            	<button class="remove-blacklist" data-mac="${mac}">
                                    <i class="fas fa-trash"></i>
                            	</button>
                            </div>
                    	`).join('')
                    	: '<div class="no-blacklist">No devices blacklisted</div>'
                    }
            	</div>
            	<div class="dialog-buttons">
                    <button class="done-button">Done</button>
            	</div>
            </div>
    	`;

    	document.body.appendChild(dialog);

    	const dialogContent = dialog.querySelector('.dialog-content');
    	dialogContent.querySelectorAll('.remove-blacklist').forEach(button => {
            button.addEventListener('click', async () => {
            	const mac = button.dataset.mac;
            	console.log("Attempting to remove MAC:", mac);
            	try {
                    let currentBlacklist = getNestedValue(currentSettings, 'clients.tvs.blacklist.mac_addresses');
                    console.log("Current blacklist before removal:", currentBlacklist);
                    if (typeof currentBlacklist === 'string') {
                    	currentBlacklist = currentBlacklist.split(',').map(m => m.trim());
                    }
                    currentBlacklist = Array.isArray(currentBlacklist) ? currentBlacklist.filter(m => m) : [];

                    const updatedList = currentBlacklist.filter(m => m !== mac);
                    console.log("Updated blacklist after removal:", updatedList);
                    await handleSettingChange('clients.tvs.blacklist.mac_addresses', updatedList);

                    const blacklistDevices = dialogContent.querySelector('.blacklist-devices');
                    const itemToRemove = button.closest('.blacklist-item');

                    if (itemToRemove) {
                    	itemToRemove.remove();

                    	if (updatedList.length === 0) {
                            blacklistDevices.innerHTML = '<div class="no-blacklist">No devices blacklisted</div>';
                    	}
                    }

                    showSuccess('Device removed from blacklist');
            	} catch (error) {
                    console.error('Error removing from blacklist:', error);
                    showError('Failed to remove device from blacklist');
            	}
            });
    	});

    	const doneButton = dialog.querySelector('.done-button');
    	if (doneButton) {
            doneButton.addEventListener('click', () => {
            	dialog.remove();
            });
    	}

    	dialog.addEventListener('click', (e) => {
            if (e.target === dialog) {
            	dialog.remove();
            }
    	});
    }

    function showAddTVDialog() {
    	const dialog = document.createElement('div');
    	dialog.className = 'trakt-confirm-dialog';

    	dialog.innerHTML = `
            <div class="dialog-content">
            	<h3>Add Smart TV</h3>
            	<div class="tv-setup-form">
                    <div class="input-group">
                    	<label>TV Type</label>
                    	<select class="setting-input" id="tv-type">
                            <option value="webos">LG (WebOS)</option>
                            <option value="tizen">Samsung (Tizen)</option>
                            <option value="android">Sony (Android)</option>
                    	</select>
                    </div>

                    <div class="scan-section">
                    	<button class="discover-button scan-button">
                            <i class="fa-solid fa-magnifying-glass"></i> Scan Network
                    	</button>
                    	<div class="dialog-separator">
                            <span>or enter manually</span>
                    	</div>
                    </div>

                    <div class="manual-section">
                    	<div class="input-group">
                            <label>TV Name</label>
                            <input type="text" class="setting-input" id="tv-name"
                                   placeholder="e.g., Living Room TV">
                    	</div>
                    	<div class="input-group">
                            <label>IP Address</label>
                            <input type="text" class="setting-input" id="tv-ip"
                                   placeholder="192.168.1.100">
                    	</div>
                    	<div class="input-group">
                            <label>MAC Address</label>
                            <input type="text" class="setting-input" id="tv-mac"
                                   placeholder="00:00:00:00:00:00">
                    	</div>
                    </div>
            	</div>
            	<div class="dialog-buttons">
                    <button class="cancel-button">Cancel</button>
                    <button class="submit-button">Add TV</button>
            	</div>
            </div>
    	`;

    	document.body.appendChild(dialog);

    	const tvTypeSelect = dialog.querySelector('#tv-type');
    	const scanButton = dialog.querySelector('.scan-button');
    	const nameInput = dialog.querySelector('#tv-name');
    	const ipInput = dialog.querySelector('#tv-ip');
    	const macInput = dialog.querySelector('#tv-mac');

    	formatMacInput(macInput);

    	scanButton.addEventListener('click', async () => {
            try {
            	const tvType = tvTypeSelect.value;
            	scanButton.disabled = true;
            	scanButton.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Scanning...';

            	const response = await fetch(`/api/tv/scan/${tvType}`);
            	if (!response.ok) {
                    throw new Error('Scan failed');
            	}

            	const data = await response.json();
            	if (data.devices && data.devices.length > 0) {
                    dialog.remove();
                    showTVSelectionDialog(tvType, data.devices);
            	} else {
                    showMessage('No TVs found. You can enter details manually.');
            	}
            } catch (error) {
            	showError(error.message || 'Failed to scan for TVs');
            } finally {
            	scanButton.disabled = false;
            	scanButton.innerHTML = '<i class="fa-solid fa-magnifying-glass"></i> Scan Network';
            }
    	});

    	dialog.querySelector('.submit-button').addEventListener('click', async () => {
            const mac = macInput.value.trim().toLowerCase();
            const name = nameInput.value.trim();
            const ip = ipInput.value.trim();
            const type = tvTypeSelect.value;

            if (!name || !ip || !mac) {
            	showError('All fields are required');
            	return;
            }

            const envControlledMacs = Object.entries(currentSettings.clients.tvs.instances || {})
            	.filter(([id, _]) => Boolean(getNestedValue(currentOverrides, `clients.tvs.instances.${id}`)))
            	.map(([_, tv]) => tv.mac.toLowerCase());

            if (envControlledMacs.includes(mac)) {
            	showError('This TV is already configured via environment variables');
            	return;
            }

            await submitTVConfig({
            	name,
            	type,
            	ip,
            	mac
            }, dialog);
    	});

    	dialog.querySelector('.cancel-button').addEventListener('click', () => {
            dialog.remove();
    	});
    }

    function showTVSelectionDialog(tvType, devices) {
    	const dialog = document.createElement('div');
    	dialog.className = 'trakt-confirm-dialog';

    	const envControlledMacs = Object.entries(currentSettings.clients.tvs.instances || {})
            .filter(([id, _]) => Boolean(getNestedValue(currentOverrides, `clients.tvs.instances.${id}`)))
            .map(([_, tv]) => tv.mac.toLowerCase());

    	const availableDevices = devices.filter(device =>
            !envControlledMacs.includes(device.mac.toLowerCase())
    	);

    	const typeDisplay = {
            'webos': 'LG',
            'tizen': 'Samsung',
            'android': 'Sony'
    	}[tvType];

    	const implName = {
            'webos': 'WebOS',
            'tizen': 'Tizen',
            'android': 'Android'
    	}[tvType];

    	dialog.innerHTML = `
            <div class="dialog-content">
            	<h3>Select ${typeDisplay} TV</h3>
            	${availableDevices.length === 0 ? `
                    <div class="no-devices">
                    	<p>No configurable TVs found. This could be because:</p>
                    	<ul>
                            <li>No TVs were detected on the network</li>
                            <li>All detected TVs are already configured via environment variables</li>
                            <li>TVs are not powered on or not connected to the network</li>
                    	</ul>
                    </div>
            	` : `
                    <div class="found-devices">
                    	${availableDevices.map((device, index) => `
                            <div class="device-info-block">
                            	<div class="device-info-header">
                                    <div class="device-info">
                                    	<div class="device-name">${typeDisplay} TV ${index + 1}</div>
                                    	<div class="device-meta">IP: ${device.ip || ''}</div>
                                    	<div class="device-meta">MAC: ${device.mac || ''}</div>
                                    </div>
                                    <div class="device-actions">
                                    	<button class="select-button"
                                                data-ip="${device.ip || ''}"
                                            	data-mac="${device.mac || ''}"
                                            	data-type="${tvType}">
                                            Select
                                    	</button>
                                    	<button class="blacklist-button"
                                            	data-mac="${device.mac || ''}"
                                            	title="Blacklist this device">
                                            <i class="fa-solid fa-ban"></i> Not a TV
                                    	</button>
                                    </div>
                            	</div>
                            	${device.warning ? `
                                    <div class="device-warning">
                                    	<i class="fa-solid fa-triangle-exclamation"></i>
					${device.warning}
                                    </div>
                            	` : ''}
                            </div>
                    	`).join('')}
                    </div>
            	`}
            	<div class="dialog-footer">
                    <button class="cancel-button">Cancel</button>
                    <button class="manual-button">Enter Manually</button>
            	</div>
            </div>
    	`;

    	dialog.querySelectorAll('.select-button').forEach(button => {
            button.addEventListener('click', () => {
            	const deviceData = {
                    ip: button.dataset.ip,
                    mac: button.dataset.mac,
                    type: button.dataset.type
            	};
            	dialog.remove();
            	showNameInputDialog(tvType, deviceData);
            });
    	});

    	dialog.querySelectorAll('.blacklist-button').forEach(button => {
            button.addEventListener('click', async () => {
            	try {
                    let currentBlacklist = getNestedValue(currentSettings, 'clients.tvs.blacklist.mac_addresses') || [];
                    if (!Array.isArray(currentBlacklist)) {
                    	currentBlacklist = [];
                    }

                    const macToAdd = button.dataset.mac;
                    if (!currentBlacklist.includes(macToAdd)) {
                    	currentBlacklist.push(macToAdd);
                    	await handleSettingChange('clients.tvs.blacklist.mac_addresses', currentBlacklist);
                    }

                    button.closest('.device-info-block').remove();
                    showSuccess('Device added to blacklist');

                    if (dialog.querySelectorAll('.device-info-block').length === 0) {
                    	dialog.querySelector('.found-devices').innerHTML =
                            '<div class="no-devices">No TV devices found</div>';
                    }
            	} catch (error) {
                    console.error('Blacklist error:', error);
                    showError('Failed to blacklist device');
            	}
            });
    	});

    	dialog.querySelector('.cancel-button').addEventListener('click', () => {
            dialog.remove();
    	});

    	dialog.querySelector('.manual-button').addEventListener('click', () => {
            dialog.remove();
            showAddTVDialog();
    	});

    	dialog.addEventListener('click', (e) => {
            if (e.target === dialog) {
            	dialog.remove();
            }
    	});

    	document.body.appendChild(dialog);
    }

    function showNameInputDialog(tvType, deviceData) {
    	const dialog = document.createElement('div');
    	dialog.className = 'trakt-confirm-dialog';

    	dialog.innerHTML = `
            <div class="dialog-content">
            	<h3>Name Your TV</h3>
            	<div class="input-group">
                    <label>TV Name</label>
                    <input type="text" class="setting-input" id="tv-name"
                           placeholder="e.g., Living Room TV">
            	</div>
            	<div class="dialog-buttons">
                    <button class="cancel-button">Cancel</button>
                    <button class="submit-button">Add TV</button>
            	</div>
            </div>
        `;

        document.body.appendChild(dialog);

        dialog.querySelector('.submit-button').addEventListener('click', () => {
            const name = dialog.querySelector('#tv-name').value.trim();
            if (!name) {
            	showError('Please enter a name for the TV');
            	return;
            }

            submitTVConfig({
            	name: name,
            	type: tvType,
            	ip: deviceData.ip,
            	mac: deviceData.mac
            }, dialog);
    	});

    	dialog.querySelector('.cancel-button').addEventListener('click', () => {
            dialog.remove();
    	});
    }

    async function submitTVConfig(config, dialog) {
    	if (!config.name || !config.ip || !config.mac) {
            showError('All fields are required');
            return;
    	}

    	const tvs = getNestedValue(currentSettings, 'clients.tvs.instances') || {};
    	const isDuplicateMAC = Object.values(tvs).some(tv =>
            tv && tv.mac && tv.mac.toLowerCase() === config.mac.toLowerCase()
    	);

    	if (isDuplicateMAC) {
            showError('A TV with this MAC address is already configured');
            return;
    	}

    	try {
            const tvConfig = {
            	enabled: true,
            	type: config.type,
            	name: config.name,
            	ip: config.ip,
            	mac: config.mac
            };

            const key = config.name.toLowerCase().replace(/[^a-z0-9]/g, '_');
            await handleSettingChange(`clients.tvs.instances.${key}`, tvConfig);
            dialog.remove();
            showSuccess('TV added successfully');

            refreshTVList(document.querySelector('.tv-list'));
    	} catch (error) {
            showError(error.message);
    	}
    }

    function getDisplayType(type) {
    	const types = {
            'webos': 'LG (WebOS)',
            'tizen': 'Samsung (Tizen)',
            'android': 'Sony (Android)'
    	};
    	return types[type] || `Unknown (${type.toUpperCase()})`;
    }

    function refreshTVList(container) {
	console.log("Current overrides:", currentOverrides);
    	console.log("Current settings:", currentSettings);
    	const tvs = getNestedValue(currentSettings, 'clients.tvs.instances') || {};

    	if (Object.keys(tvs).length === 0) {
            container.innerHTML = '<div class="no-tvs">No Smart TVs configured</div>';
            return;
    	}

    	container.innerHTML = Object.entries(tvs)
            .filter(([_, tv]) => tv !== undefined && tv !== null && typeof tv === 'object')
            .map(([id, tv]) => {
		const name = tv.name || id.split('_').map(word => word.charAt(0).toUpperCase() + word.slice(1)).join(' ');
            	const type = tv.type || 'unknown';
            	const ip = tv.ip || 'Not set';
            	const isEnabled = tv.enabled !== false; 

            	const isEnvControlled = Boolean(
                    getNestedValue(currentOverrides, `clients.tvs.instances.${id}`)
            	);

		return `
    		    <div class="tv-entry" data-id="${id}">
        		<div class="tv-header">
            		    <div class="tv-title-section">
                		<div class="tv-name">${name}</div>
                		${isEnvControlled ? `<div class="env-override">Set by environment variable</div>` : ''}
            		    </div>
            		    <div class="tv-type small">${getDisplayType(type)}</div>
        		</div>
        		<div class="tv-details">
            		    IP: ${ip}
        		</div>
        		<div class="tv-toggle-section">
            		    <label>Enabled</label>
            		    <div class="toggle ${isEnabled ? 'active' : ''} ${isEnvControlled ? 'disabled' : ''}"
                 		data-tv-id="${id}"
                 		role="switch"
                 		aria-checked="${isEnabled}">
            		    </div>
        		</div>
        		<div class="tv-actions">
            		    <button class="tv-action test" data-tv-id="${id}">
                		<i class="fa-solid fa-plug"></i> Test
            		    </button>
            		    ${!isEnvControlled ? `
                		<button class="tv-action edit" data-tv-id="${id}">
                    		    <i class="fa-solid fa-edit"></i> Edit
                		</button>
                		<button class="tv-action delete" data-tv-id="${id}">
                    		    <i class="fa-solid fa-trash"></i> Delete
                		</button>
            		    ` : ''}
        		</div>
    		    </div>
		`;
        }).join('');

    	container.querySelectorAll('.tv-toggle-section .toggle:not(.disabled)').forEach(toggle => {
            toggle.addEventListener('click', async () => {
            	const tvId = toggle.getAttribute('data-tv-id');
            	const tv = getNestedValue(currentSettings, `clients.tvs.instances.${tvId}`);
            	if (!tv) return;

            	const newEnabled = !tv.enabled;
            	const updatedTV = { ...tv, enabled: newEnabled };

            	try {
                    await handleSettingChange(`clients.tvs.instances.${tvId}`, updatedTV);
                    toggle.classList.toggle('active');
                    toggle.setAttribute('aria-checked', newEnabled);
            	} catch (error) {
                    showError('Failed to update TV status');
            	}
            });
    	});

    	container.querySelectorAll('.tv-action.test').forEach(button => {
            button.addEventListener('click', () => {
            	const tvId = button.getAttribute('data-tv-id');
            	testTVConnection(tvId);
            });
    	});

    	container.querySelectorAll('.tv-action.edit').forEach(button => {
            button.addEventListener('click', () => {
            	const tvId = button.getAttribute('data-tv-id');
            	editTV(tvId);
            });
    	});

    	container.querySelectorAll('.tv-action.delete').forEach(button => {
            button.addEventListener('click', () => {
            	const tvId = button.getAttribute('data-tv-id');
            	deleteTV(tvId);
            });
    	});
    }

    function getDisplayType(type, model) {
    	const types = {
            'webos': 'LG (WebOS)',
            'tizen': 'Samsung (Tizen)',
            'android': 'Sony (Android)'
    	};
        return types[type] || `${model.toUpperCase()} (${type.toUpperCase()})`;
    }

    async function testTVConnection(id) {
    	const button = document.querySelector(`[data-id="${id}"] .tv-action.test`);
    	const originalHtml = button.innerHTML;

    	try {
            button.disabled = true;
            button.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Testing...';

            const response = await fetch(`/api/tv/test/${id}`);
            const data = await response.json();

            if (response.ok && data.success) {
            	showSuccess('TV connection successful');
            } else {
            	throw new Error(data.error || 'Connection failed');
            }
    	} catch (error) {
            showError(error.message);
    	} finally {
            button.disabled = false;
            button.innerHTML = originalHtml;
    	}
    }

    function editTV(id) {
    	const tv = getNestedValue(currentSettings, `clients.tvs.instances.${id}`);
    	if (!tv) return;

    	const dialog = document.createElement('div');
    	dialog.className = 'trakt-confirm-dialog';

    	dialog.innerHTML = `
            <div class="dialog-content">
            	<h3>Edit ${tv.name}</h3>
                <div class="tv-setup-form">
                    <div class="input-group">
                    	<label>IP Address</label>
                    	<input type="text" class="setting-input" id="tv-ip" value="${tv.ip}">
                    </div>
                    <div class="input-group">
                    	<label>MAC Address</label>
                    	<input type="text" class="setting-input" id="tv-mac" value="${tv.mac}">
                    </div>
                </div>
                <div class="dialog-buttons">
                    <button class="cancel-button">Cancel</button>
                    <button class="submit-button">Save Changes</button>
            	</div>
            </div>
    	`;

    	document.body.appendChild(dialog);

    	formatMacInput(dialog.querySelector('#tv-mac'));

    	dialog.querySelector('.submit-button').addEventListener('click', async () => {
            const ip = dialog.querySelector('#tv-ip').value.trim();
            const mac = dialog.querySelector('#tv-mac').value.trim();

            if (!ip || !mac) {
            	showError('All fields are required');
            	return;
            }

            if (mac.toLowerCase() !== tv.mac.toLowerCase()) {
            	const tvs = getNestedValue(currentSettings, 'clients.tvs.instances') || {};
            	const isDuplicateMAC = Object.values(tvs).some(existingTv =>
                    existingTv &&
                    existingTv.mac &&
                    existingTv.mac.toLowerCase() === mac.toLowerCase()
            	);

            	if (isDuplicateMAC) {
                    showError('A TV with this MAC address is already configured');
                    return;
            	}
            }

            try {
            	const updatedTV = { ...tv, ip, mac };
            	await handleSettingChange(`clients.tvs.instances.${id}`, updatedTV);
            	dialog.remove();
            	showSuccess('TV updated successfully');
            	refreshTVList(document.querySelector('.tv-list'));
            } catch (error) {
            	showError(error.message);
            }
    	});

    	dialog.querySelector('.cancel-button').addEventListener('click', () => {
            dialog.remove();
    	});
    }

    function deleteTV(id) {
    	const tv = getNestedValue(currentSettings, `clients.tvs.instances.${id}`);
    	if (!tv) return;

    	const dialog = document.createElement('div');
    	dialog.className = 'trakt-confirm-dialog';

    	const name = tv.name || id;

    	dialog.innerHTML = `
            <div class="dialog-content">
            	<h3>Delete TV</h3>
            	<p>Are you sure you want to remove ${name}?</p>
            	<div class="dialog-buttons">
                    <button class="cancel-button">Cancel</button>
                    <button class="delete-button">Delete</button>
            	</div>
            </div>
    	`;

    	document.body.appendChild(dialog);

    	dialog.querySelector('.delete-button').addEventListener('click', async () => {
            try {
            	await handleSettingChange(`clients.tvs.instances.${id}`, null); 
            	dialog.remove();
            	showSuccess('TV removed successfully');
            	refreshTVList(document.querySelector('.tv-list'));
            } catch (error) {
            	showError(error.message);
            }
    	});

    	dialog.querySelector('.cancel-button').addEventListener('click', () => {
            dialog.remove();
    	});
    }

    function formatMacInput(input) {
    	input.addEventListener('input', (e) => {
            let value = e.target.value.replace(/[^0-9a-fA-F]/g, '');
            if (value.length > 12) value = value.slice(0, 12);
            const formatted = value.match(/.{1,2}/g)?.join(':') || value;
            input.value = formatted.toUpperCase();
    	});
    }

    async function handleTraktToggleChange(newState) {
        console.log('Handling Trakt toggle change:', newState);

        if (traktStatus.env_controlled) {
            showError('Trakt setting is controlled by environment variables and cannot be changed here.');
            return;
        }

        try {
            const csrfToken = getCsrfToken();
            if (!csrfToken) {
                showError("CSRF Token missing. Please refresh the page.");
                return;
            }

            const response = await fetch('/trakt/settings', { 
                method: 'PUT',
                headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': csrfToken
                },
                body: JSON.stringify({ enabled: newState })
            });

            if (!response.ok) {
                let errorMessage = 'Failed to update Trakt setting';
                try {
                    const contentType = response.headers.get('content-type');
                    if (contentType && contentType.includes('application/json')) {
                        const errorData = await response.json();
                        errorMessage = errorData.message || errorData.error || JSON.stringify(errorData);
                    } else {
                        errorMessage = await response.text();
                    }
                } catch (parseError) {
                    console.error('Error parsing error response:', parseError);
                    errorMessage = `Server returned status ${response.status}, but failed to parse error response.`;
                }
                throw new Error(errorMessage);
            }

            const result = await response.json();
            if (result.status === 'success') {
                showSuccess(`Trakt integration ${newState ? 'enabled' : 'disabled'}`);
                traktStatus.enabled = newState;
                sessionStorage.setItem('collections_force_refresh', '1');
            } else {
                 throw new Error(result.message || 'Failed to update Trakt setting');
            }

        } catch (error) {
            console.error('Error updating Trakt setting:', error);
            showError(error.message || 'Failed to update Trakt setting');
        }
    }


    async function initialize() {
    	try {
            const authResponse = await fetch('/api/auth/check');
            if (!authResponse.ok) throw new Error('Failed to check authentication');
            const authData = await authResponse.json();
            const isAuthenticated = authData.authenticated;
            const isAdmin = isAuthenticated && authData.is_admin;
            const serviceType = isAuthenticated ? authData.service_type : null;
            const isServiceUser = serviceType && ['plex', 'jellyfin', 'emby'].includes(serviceType);
            const isPlexManagedUser = serviceType === 'plex_managed';

            window.isAuthenticated = isAuthenticated;
            window.isAdminUser = isAdmin;
            window.serviceType = serviceType;
            window.isServiceUser = isServiceUser;
            window.isPlexManagedUser = isPlexManagedUser;
        
            const response = await fetch('/api/settings');
            if (!response.ok) throw new Error('Failed to load settings');
            const data = await response.json();

            currentSettings = data.settings;
            currentOverrides = data.env_overrides;

            window.userPreferences = null;
            try {
                const prefResponse = await fetch('/api/user/preferences');
                if (prefResponse.ok) window.userPreferences = await prefResponse.json();
            } catch (_) {}

            try {
                await refreshTrackingStatus();
            } catch (statusError) {
                console.error('Error fetching tracking status:', statusError);
            }

            renderNavigation();
            settingsRoot.replaceChildren(container);
            openCurrentTab();
            window.addEventListener('hashchange', openCurrentTab);
            initFinder();

            const backButton = header.querySelector('.back-button');
            if (backButton) {
            	backButton.addEventListener('click', async (e) => {
                    e.preventDefault(); 

                    try {
                    	const response = await fetch('/debug_service');
                    	const data = await response.json();

                    	if (data.service === 'plex' && !data.cache_file_exists) {
                            const loadingOverlay = document.createElement('div');
                            loadingOverlay.id = 'loading-overlay';
                            loadingOverlay.className = 'cache-building';
                            loadingOverlay.innerHTML = `
                            	<div id="loading-content" class="custom-loading">
                                    <h3>Building Movie Library</h3>
                                    <div class="loading-text">Loading movies: <span class="loading-count">0/0</span></div>
                                    <div id="loading-bar-container">
                                    	<div id="loading-progress"></div>
                                    </div>
                            	</div>
                            `;
                            document.body.appendChild(loadingOverlay);

                            const socket = io();

                            socket.on('loading_progress', (data) => {
                            	const progressBar = document.getElementById('loading-progress');
                            	const loadingCount = document.querySelector('.loading-count');

                            	if (progressBar && loadingCount) {
                                    progressBar.style.width = `${data.progress * 100}%`;
                                    loadingCount.textContent = `${data.current}/${data.total}`;
                            	}
                            });

                            socket.on('loading_complete', () => {
                            	window.location.href = '/';
                            });

                            await fetch('/start_loading');
                    	} else {
                            window.location.href = '/';
                    	}
                    } catch (error) {
                    	console.error('Error checking cache status:', error);
                    	window.location.href = '/';
                    }
            	});
            }

            const dropdown = header.querySelector('.dropdown');
            const sponsor = dropdown.querySelector('button');
            function setExpanded(expanded) {
                dropdown.classList.toggle('active', expanded);
                sponsor.setAttribute('aria-expanded', String(expanded));
            }
            sponsor.addEventListener('click', () => setExpanded(!dropdown.classList.contains('active')));
            document.addEventListener('click', event => {
                if (!dropdown.contains(event.target)) setExpanded(false);
            });
            dropdown.addEventListener('focusout', event => {
                if (!dropdown.contains(event.relatedTarget)) setExpanded(false);
            });
            dropdown.addEventListener('keydown', event => {
                if (event.key === 'Escape') {
                    setExpanded(false);
                    sponsor.focus();
                }
            });
        } catch (error) {
            console.error('Error loading settings:', error);
            settingsRoot.innerHTML = '<div class="settings-loading" role="alert">Couldn’t load settings. <a href="">Try again</a></div>';
        }
    }

    const fieldsByKey = new Map(
        Object.values(sections).flatMap(page => page.sections || [page])
            .flatMap(section => section.fields.map(field => [field.key, field]))
    );

    function canOpen(tabName) {
        const definition = tabDefinitions.find(item => item.tab === tabName);
        if (!definition || (definition.adminOnly && !window.isAdminUser)) return false;
        if (window.isAdminUser) return true;
        if (tabName === 'clients') return !window.isServiceUser && !window.isPlexManagedUser;
        return tabName !== 'integrations';
    }

    function visibleSections(tabName) {
        if (!canOpen(tabName)) return [];
        const page = sections[tabName] || sections.integrations;
        // A provider group has a single destination even though its definition
        // lives alongside the other integrations.
        return (page.sections || [page]).filter(section =>
            (!section.adminOnly || window.isAdminUser) &&
            (section.view ? section.view === tabName : page === sections[tabName])
        );
    }

    function renderNavigation() {
        for (const { tab, label, icon, hint } of tabDefinitions) {
            if (!canOpen(tab)) continue;
            if (isCinema) category.add(new Option(label, tab));
            const link = document.createElement('a');
            link.className = 'tab';
            link.href = `#${tab}`;
            link.dataset.tab = tab;
            link.setAttribute('aria-controls', contentContainer.id);
            link.innerHTML = `<i class="fa-solid ${icon}" aria-hidden="true"></i>
                <span>${label}${hint ? `<small>${hint}</small>` : ''}</span>`;
            tabs.appendChild(link);
        }
    }

    function openCurrentTab() {
        let name = window.location.hash.slice(1);
        if (name === 'integrations' && !window.isAdminUser) name = 'tracking';
        if (!canOpen(name)) {
            name = window.isAdminUser ? 'media' : (window.isServiceUser || window.isPlexManagedUser) ? 'tracking' : 'features';
        }
        loadTabContent(name);
        contentContainer.scrollTop = 0;
        if (category.offsetWidth) {
            if (header.getBoundingClientRect().top < 0) header.scrollIntoView({block: 'start'});
            return;
        }
        if (tabs.getBoundingClientRect().top < 0) tabs.scrollIntoView({ block: 'start' });
        const active = tabs.querySelector('.active');
        if (tabs.scrollWidth > tabs.clientWidth) active.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }

    function renderSetupMessage() {
        const services = [
            { name: 'Plex', ...currentSettings.plex, credentials: ['url', 'token', 'movie_libraries'] },
            { name: 'Jellyfin', ...currentSettings.jellyfin, credentials: ['url', 'api_key', 'user_id'] },
            { name: 'Emby', ...currentSettings.emby, credentials: ['url', 'api_key', 'user_id'] }
        ].filter(service => service.enabled);
        const incomplete = services.filter(service => service.credentials.some(key => !service[key]?.length));
        if (services.length && !incomplete.length) return;
        const message = document.createElement('div');
        message.className = 'setup-message';
        const title = document.createElement('h2');
        const text = document.createElement('p');
        if (services.length) {
            title.textContent = 'Finish connecting your library';
            text.textContent = `Complete the settings below for ${incomplete.map(item => item.name).join(', ')}.`;
        } else {
            title.textContent = 'Connect your first library';
            text.textContent = 'Enable Plex, Jellyfin or Emby, then enter your server URL and sign in. You can connect more than one server.';
        }
        message.append(title, text);
        contentContainer.appendChild(message);
    }

    function loadTabContent(tabName) {
        const groups = visibleSections(tabName);
        if (!groups.length) return;
        for (const link of tabs.children) {
            const active = link.dataset.tab === tabName;
            link.classList.toggle('active', active);
            if (active) link.setAttribute('aria-current', 'page');
            else link.removeAttribute('aria-current');
        }
        contentContainer.dataset.tab = tabName;
        const section = tabDefinitions.find(item => item.tab === tabName);
        if (isCinema) {
            category.value = tabName;
            category.parentNode.firstElementChild.className = 'fa-solid ' + section.icon;
        }
        settingsRoot.dataset.screenDetail = section?.label || 'Movie Roulette';
        contentContainer.replaceChildren();
        if (tabName === 'media') renderSetupMessage();
        for (const group of groups) {
            const panel = renderSettingsSection(group.title, currentSettings, currentOverrides, group.fields);
            if (group.view) panel.dataset.view = group.view;
            contentContainer.appendChild(panel);
        }
    }

    function redrawTracking() {
        const tab = contentContainer.dataset.tab;
        if (tab === 'tracking') loadTabContent(tab);
    }

    function initFinder() {
        const dialog = document.getElementById('settingsSearch');
        const input = document.getElementById('settingQuery');
        const list = document.getElementById('settingMatches');
        const total = document.getElementById('settingTotal');
        const trigger = document.getElementById('findSetting');
        const entries = [];
        for (const { tab, label, hint } of tabDefinitions) {
            for (const group of visibleSections(tab)) {
                for (const field of group.fields) {
                    if (field.adminOnly && !window.isAdminUser) continue;
                    const title = field.label || group.title;
                    const category = [label, group.title].filter((value, i, all) =>
                        value !== title && all.indexOf(value) === i).join(' · ');
                    const search = [title, category, field.key, field.group, hint, field.keywords]
                        .join(' ').toLowerCase().replace(/[_.]/g, ' ');
                    entries.push({ tab, title, category, search, key: field.key });
                }
            }
        }

        let results = [];
        let index = 0;
        function select(next) {
            if (!results.length) return;
            list.children[index]?.setAttribute('aria-selected', 'false');
            index = (next + results.length) % results.length;
            const item = list.children[index];
            item.setAttribute('aria-selected', 'true');
            input.setAttribute('aria-activedescendant', item.id);
            item.scrollIntoView({ block: 'nearest' });
        }

        function open(entry) {
            dialog.close();
            if (location.hash !== `#${entry.tab}`) history.pushState(null, '', `#${entry.tab}`);
            openCurrentTab();
            const field = contentContainer.querySelector(`[data-setting="${entry.key}"]`);
            if (!field) return;
            field.classList.add('search-hit');
            field.scrollIntoView({ block: 'center' });
            const control = field.querySelector('input:not(:disabled), select:not(:disabled), button:not(:disabled)');
            field.tabIndex = -1;
            (control?.getClientRects().length ? control : field).focus({ preventScroll: true });
            setTimeout(() => field.classList.remove('search-hit'), 2000);
        }

        function filter() {
            const words = input.value.toLowerCase().trim().split(/\s+/);
            results = entries.filter(entry => words.every(word => entry.search.includes(word)));
            list.replaceChildren();
            input.removeAttribute('aria-activedescendant');
            results.forEach((entry, i) => {
                const item = document.createElement('li');
                item.id = `setting-match-${i}`;
                item.setAttribute('role', 'option');
                item.textContent = entry.title;
                const category = document.createElement('small');
                category.textContent = entry.category;
                item.appendChild(category);
                item.addEventListener('click', () => open(entry));
                list.appendChild(item);
            });
            total.textContent = results.length
                ? `${results.length} setting${results.length === 1 ? '' : 's'}` : 'No matching settings';
            select(0);
        }

        trigger.addEventListener('click', () => {
            input.value = '';
            dialog.showModal();
            filter();
        });
        document.addEventListener('keydown', event => {
            if (event.key !== '/' || event.ctrlKey || event.altKey || event.metaKey || event.defaultPrevented ||
                event.target.closest('input, textarea, select, [contenteditable]') ||
                document.querySelector('dialog[open], .trakt-confirm-dialog, .settings-modal, .custom-modal')) return;
            event.preventDefault();
            trigger.click();
        });
        dialog.querySelector('button').addEventListener('click', () => dialog.close());
        // Text selected in the field can be released on the backdrop.
        let pressed;
        dialog.addEventListener('pointerdown', event => { pressed = event.target; });
        dialog.addEventListener('click', event => { if (event.target === dialog && pressed === dialog) dialog.close(); });
        input.addEventListener('input', filter);
        input.addEventListener('keydown', event => {
            if (!results.length || !['Enter', 'ArrowUp', 'ArrowDown'].includes(event.key)) return;
            event.preventDefault();
            if (event.key === 'Enter') open(results[index]);
            else select(index + (event.key === 'ArrowDown' ? 1 : -1));
        });
    }

    function showPinDialog(pin) {
        const dialog = document.createElement('div');
        dialog.className = 'trakt-confirm-dialog';
        dialog.innerHTML = `
            <div class="dialog-content">
                <h3><i class="fa-brands fa-plex"></i> Enter PIN on Plex.tv</h3>
                <p>Enter this PIN on the Plex website:</p>
                <div class="pin-display">
                    <span class="pin-code">${pin}</span>
                    <button class="pin-copy-btn" title="Copy PIN"><i class="fa-solid fa-copy"></i></button>
                </div>
                <p class="pin-instructions">A Plex.tv tab has been opened. Enter this PIN there to link Movie Roulette.</p>
                <div class="dialog-buttons">
                    <button class="cancel-button">Cancel</button>
                </div>
            </div>
        `;

        document.body.appendChild(dialog);

        dialog.querySelector('.cancel-button').addEventListener('click', () => {
            dialog.remove();
        });

        dialog.querySelector('.pin-copy-btn').addEventListener('click', () => {
            navigator.clipboard.writeText(pin).then(() => {
                const btn = dialog.querySelector('.pin-copy-btn');
                btn.innerHTML = '<i class="fa-solid fa-check"></i>';
                setTimeout(() => { btn.innerHTML = '<i class="fa-solid fa-copy"></i>'; }, 2000);
            });
        });

        return dialog;
    }

    function renderServiceTestButton(service, getCredentialsFn) {
        const row = document.createElement('div');
        row.className = 'service-test-row';

        const btn = document.createElement('button');
        btn.className = 'service-test-button';
        btn.innerHTML = '<i class="fa-solid fa-plug"></i> Test';
        row.appendChild(btn);

        const errorLabel = document.createElement('span');
        errorLabel.className = 'test-error-label';
        row.appendChild(errorLabel);

        let resetTimer = null;

        btn.addEventListener('click', async (e) => {
            e.stopPropagation();
            const creds = getCredentialsFn();

            const missing = service === 'plex'
                ? (!creds.url || !creds.token)
                : (!creds.url || !creds.api_key);

            if (missing) {
                showError('Please configure URL and credentials first');
                return;
            }

            clearTimeout(resetTimer);
            btn.disabled = true;
            btn.classList.remove('test-success', 'test-error');
            errorLabel.textContent = '';
            btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Testing...';

            try {
                const resp = await fetch('/api/media/test_connection', {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json',
                        'X-CSRFToken': getCsrfToken()
                    },
                    body: JSON.stringify(creds)
                });
                const data = await resp.json();

                if (data.ok) {
                    btn.classList.add('test-success');
                    btn.innerHTML = `<i class="fa-solid fa-check"></i> Connected${data.label ? ' · ' + data.label : ''}`;
                    resetTimer = setTimeout(() => {
                        btn.classList.remove('test-success');
                        btn.innerHTML = '<i class="fa-solid fa-plug"></i> Test';
                        btn.disabled = false;
                    }, 4000);
                } else {
                    btn.classList.add('test-error');
                    btn.innerHTML = '<i class="fa-solid fa-xmark"></i> Failed';
                    errorLabel.textContent = data.error || 'Connection failed';
                    resetTimer = setTimeout(() => {
                        btn.classList.remove('test-error');
                        btn.innerHTML = '<i class="fa-solid fa-plug"></i> Test';
                        errorLabel.textContent = '';
                        btn.disabled = false;
                    }, 5000);
                }
            } catch (err) {
                btn.classList.add('test-error');
                btn.innerHTML = '<i class="fa-solid fa-xmark"></i> Failed';
                errorLabel.textContent = err.message;
                resetTimer = setTimeout(() => {
                    btn.classList.remove('test-error');
                    btn.innerHTML = '<i class="fa-solid fa-plug"></i> Test';
                    errorLabel.textContent = '';
                    btn.disabled = false;
                }, 5000);
            }
        });

        return row;
    }

    function renderPlexTokenConfig(container) {
        const isEnvControlled = Boolean(getNestedValue(currentOverrides, 'plex.token'));

        if (isEnvControlled) {
            const wrapper = document.createElement('div');
            wrapper.className = 'plex-token-wrapper';
            const overrideIndicator = document.createElement('div');
            overrideIndicator.className = 'env-override';
            overrideIndicator.textContent = 'Set by environment variable';
            wrapper.appendChild(overrideIndicator);
            container.appendChild(wrapper);
            return;
        }

        const savedToken = getNestedValue(currentSettings, 'plex.token') || '';
        const isConfigured = savedToken === '***';

        const doPlexPinFlow = async (getTokenBtn, onSuccess) => {
            try {
                const plexUrl = getNestedValue(currentSettings, 'plex.url');
                if (!plexUrl) { showError('Please enter Plex URL first'); return; }
                getTokenBtn.disabled = true;
                getTokenBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Getting token...';
                const response = await fetch('/api/plex/get_token', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() }
                });
                if (!response.ok) throw new Error('Failed to initiate Plex authentication');
                const data = await response.json();
                const authWindow = window.open(data.auth_url, 'PlexAuth', 'width=800,height=600,location=yes,status=yes,scrollbars=yes');
                if (!authWindow) throw new Error('Popup was blocked. Please allow popups for this site.');
                const pinDialog = showPinDialog(data.pin);
                let attempts = 0;
                const maxAttempts = 60;
                const checkAuth = setInterval(async () => {
                    try {
                        if (attempts >= maxAttempts) {
                            clearInterval(checkAuth);
                            authWindow.close();
                            throw new Error('Authentication timed out');
                        }
                        attempts++;
                        const statusResponse = await fetch(`/api/plex/check_auth/${data.client_id}`);
                        const statusData = await statusResponse.json();
                        if (statusData.token) {
                            clearInterval(checkAuth);
                            authWindow.close();
                            await handleSettingChange('plex.token', statusData.token);
                            if (onSuccess) onSuccess();
                        }
                    } catch (err) {
                        if (err.message !== 'Authentication timed out') {
                            clearInterval(checkAuth);
                            showError(err.message);
                        }
                    }
                }, 2000);
                const windowCheck = setInterval(() => {
                    if (authWindow.closed) {
                        clearInterval(checkAuth);
                        clearInterval(windowCheck);
                        pinDialog.remove();
                        getTokenBtn.disabled = false;
                        getTokenBtn.innerHTML = '<i class="fa-solid fa-key"></i> Get Token via Plex.tv';
                    }
                }, 1000);
            } catch (error) {
                showError(error.message);
            } finally {
                getTokenBtn.disabled = false;
                getTokenBtn.innerHTML = '<i class="fa-solid fa-key"></i> Get Token via Plex.tv';
            }
        };

        const wrapper = document.createElement('div');
        wrapper.className = 'auth-config-wrapper';

        const configuredCard = document.createElement('div');
        configuredCard.className = 'credentials-configured-card';
        if (!isConfigured) configuredCard.classList.add('hidden');

        const cardHeader = document.createElement('div');
        cardHeader.className = 'credentials-configured-header';
        cardHeader.innerHTML = '<i class="fa-solid fa-circle-check"></i> Token Configured';
        configuredCard.appendChild(cardHeader);

        const credList = document.createElement('div');
        credList.className = 'credentials-list';
        credList.innerHTML = `
            <div class="credential-row">
                <span class="credential-label">Token</span>
                <span class="credential-dots">••••••••••••</span>
            </div>`;
        configuredCard.appendChild(credList);

        const reconnectBtn = document.createElement('button');
        reconnectBtn.className = 'auth-reconnect-btn';
        reconnectBtn.innerHTML = '<i class="fa-solid fa-arrows-rotate"></i> Reconnect';
        configuredCard.appendChild(reconnectBtn);
        wrapper.appendChild(configuredCard);

        const loginForm = document.createElement('div');
        loginForm.className = 'auth-login-form';
        if (isConfigured) loginForm.classList.add('hidden');

        const getTokenBtn = document.createElement('button');
        getTokenBtn.className = 'discover-button';
        getTokenBtn.innerHTML = '<i class="fa-solid fa-key"></i> Get Token via Plex.tv';
        loginForm.appendChild(getTokenBtn);

        const cancelBtn = document.createElement('button');
        cancelBtn.className = 'auth-cancel-btn';
        cancelBtn.innerHTML = '<i class="fa-solid fa-xmark"></i> Cancel';
        cancelBtn.style.display = isConfigured ? '' : 'none';
        loginForm.appendChild(cancelBtn);

        wrapper.appendChild(loginForm);
        container.appendChild(wrapper);

        const showConfigured = () => {
            configuredCard.classList.remove('hidden');
            loginForm.classList.add('hidden');
        };
        const showLogin = () => {
            configuredCard.classList.add('hidden');
            loginForm.classList.remove('hidden');
        };

        reconnectBtn.addEventListener('click', showLogin);
        cancelBtn.addEventListener('click', showConfigured);
        getTokenBtn.addEventListener('click', () => doPlexPinFlow(getTokenBtn, () => {
            setNestedValue(currentSettings, 'plex.token', '***');
            cancelBtn.style.display = '';
            showConfigured();
        }));
    }

    function renderPlexLibrariesConfig(container) {
        const isEnvControlled = Boolean(getNestedValue(currentOverrides, 'plex.movie_libraries'));

        if (isEnvControlled) {
            const wrapper = document.createElement('div');
            wrapper.className = 'plex-libraries-wrapper';
            const overrideIndicator = document.createElement('div');
            overrideIndicator.className = 'env-override';
            overrideIndicator.textContent = 'Set by environment variable';
            wrapper.appendChild(overrideIndicator);
            container.appendChild(wrapper);
            return;
        }

        const savedLibsRaw = getNestedValue(currentSettings, 'plex.movie_libraries') || '';
        const savedLibs = savedLibsRaw.split(',').map(l => l.trim()).filter(Boolean);

        const wrapper = document.createElement('div');
        wrapper.className = 'plex-libraries-heroui';

        const pillRow = document.createElement('div');
        pillRow.className = 'libraries-pill-row';
        if (!savedLibs.length) pillRow.classList.add('hidden');

        const renderPills = (libs) => {
            pillRow.innerHTML = '';
            libs.forEach(lib => {
                const pill = document.createElement('span');
                pill.className = 'lib-pill';
                pill.textContent = lib;
                pillRow.appendChild(pill);
            });
            const editBtn = document.createElement('button');
            editBtn.className = 'lib-edit-btn';
            editBtn.textContent = 'Edit';
            editBtn.addEventListener('click', () => {
                pillRow.classList.add('hidden');
                editRow.classList.remove('hidden');
            });
            pillRow.appendChild(editBtn);
        };
        renderPills(savedLibs);
        wrapper.appendChild(pillRow);

        const editRow = document.createElement('div');
        editRow.className = 'libraries-edit-row';
        if (savedLibs.length) editRow.classList.add('hidden');

        const librariesInput = createInput('text', savedLibsRaw, false, null, 'Comma-separated library names');
        editRow.appendChild(librariesInput);

        const fetchBtn = document.createElement('button');
        fetchBtn.className = 'discover-button';
        fetchBtn.innerHTML = '<i class="fa-solid fa-sync"></i> Fetch Libraries';
        fetchBtn.addEventListener('click', async () => {
            try {
                const plexUrl = getNestedValue(currentSettings, 'plex.url');
                const plexToken = getNestedValue(currentSettings, 'plex.token');
                if (!plexUrl || !plexToken) { showError('Please configure Plex URL and token first'); return; }
                fetchBtn.disabled = true;
                fetchBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Fetching...';
                const response = await fetch('/api/plex/libraries', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
                    body: JSON.stringify({ plex_url: plexUrl, plex_token: plexToken })
                });
                if (!response.ok) throw new Error('Failed to fetch libraries');
                const data = await response.json();
                showLibraryDialog(data.libraries, librariesInput);
            } catch (error) {
                showError(error.message);
            } finally {
                fetchBtn.disabled = false;
                fetchBtn.innerHTML = '<i class="fa-solid fa-sync"></i> Fetch Libraries';
            }
        });
        editRow.appendChild(fetchBtn);

        const doneBtn = document.createElement('button');
        doneBtn.className = 'lib-edit-btn';
        doneBtn.textContent = 'Done';
        doneBtn.addEventListener('click', async () => {
            const val = librariesInput.value.trim();
            await handleSettingChange('plex.movie_libraries', val);
            const newLibs = val.split(',').map(l => l.trim()).filter(Boolean);
            renderPills(newLibs);
            if (newLibs.length) {
                pillRow.classList.remove('hidden');
                editRow.classList.add('hidden');
            }
        });
        editRow.appendChild(doneBtn);
        wrapper.appendChild(editRow);
        container.appendChild(wrapper);
    }

    function showLibraryDialog(libraries, inputElement) {
        const dialog = document.createElement('div');
        dialog.className = 'trakt-confirm-dialog';

        const currentLibraries = inputElement.value.split(',').map(lib => lib.trim());

        dialog.innerHTML = `
            <div class="dialog-content">
                <h3>Select Movie Libraries</h3>
                <div class="library-select">
                    ${libraries.map(library => `
                        <label class="library-option">
                            <input type="checkbox" value="${library}"
                                ${currentLibraries.includes(library) ? 'checked' : ''}>
                            <span>${library}</span>
                        </label>
                    `).join('')}
                </div>
                <div class="dialog-buttons">
                    <button class="cancel-button">Cancel</button>
                    <button class="submit-button">Save Selection</button>
                </div>
            </div>
        `;

        document.body.appendChild(dialog);

        dialog.querySelector('.submit-button').addEventListener('click', async () => {
            const selectedLibraries = Array.from(dialog.querySelectorAll('input[type="checkbox"]:checked'))
                .map(cb => cb.value);

            await handleSettingChange('plex.movie_libraries', selectedLibraries.join(','));
            inputElement.value = selectedLibraries.join(',');
            dialog.remove();
        });

        dialog.querySelector('.cancel-button').addEventListener('click', () => {
            dialog.remove();
        });
    }

    function renderJellyfinAuthConfig(container) {
        const isEnvControlled = Boolean(
            getNestedValue(currentOverrides, 'jellyfin.api_key') ||
            getNestedValue(currentOverrides, 'jellyfin.user_id')
        );

        if (isEnvControlled) {
            const wrapper = document.createElement('div');
            wrapper.className = 'jellyfin-auth-wrapper';
            const overrideIndicator = document.createElement('div');
            overrideIndicator.className = 'env-override';
            overrideIndicator.textContent = 'Set by environment variable';
            wrapper.appendChild(overrideIndicator);
            container.appendChild(wrapper);
            return;
        }

        const savedApiKey = getNestedValue(currentSettings, 'jellyfin.api_key') || '';
        const savedUserId = getNestedValue(currentSettings, 'jellyfin.user_id') || '';
        const isConfigured = savedApiKey === '***' || savedUserId === '***';

        const doLogin = async (usernameInput, passwordInput, loginButton, onSuccess) => {
            try {
                const jellyfinUrl = getNestedValue(currentSettings, 'jellyfin.url');
                if (!jellyfinUrl) { showError('Please enter Jellyfin URL first'); return; }
                const username = usernameInput.value.trim();
                const password = passwordInput.value;
                if (!username || !password) { showError('Please enter both username and password'); return; }
                loginButton.disabled = true;
                loginButton.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Authenticating...';
                const response = await fetch('/api/jellyfin/auth', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
                    body: JSON.stringify({ server_url: jellyfinUrl, username, password })
                });
                const data = await response.json();
                if (!response.ok) throw new Error(data.error || 'Failed to authenticate');
                await handleSettingChange('jellyfin.api_key', data.api_key, true);
                await handleSettingChange('jellyfin.user_id', data.user_id, true);
                usernameInput.value = '';
                passwordInput.value = '';
                showSuccess('Successfully retrieved Jellyfin credentials');
                if (onSuccess) onSuccess();
            } catch (error) {
                showError(error.message);
            } finally {
                loginButton.disabled = false;
                loginButton.innerHTML = '<i class="fa-solid fa-key"></i> Connect';
            }
        };

        const wrapper = document.createElement('div');
        wrapper.className = 'auth-config-wrapper';

        const configuredCard = document.createElement('div');
        configuredCard.className = 'credentials-configured-card';
        if (!isConfigured) configuredCard.classList.add('hidden');

        const cardHeader = document.createElement('div');
        cardHeader.className = 'credentials-configured-header';
        cardHeader.innerHTML = '<i class="fa-solid fa-circle-check"></i> Credentials Configured';
        configuredCard.appendChild(cardHeader);

        const credList = document.createElement('div');
        credList.className = 'credentials-list';
        credList.innerHTML = `
            <div class="credential-row">
                <span class="credential-label">API Key</span>
                <span class="credential-dots">••••••••••••</span>
            </div>
            <div class="credential-row">
                <span class="credential-label">User ID</span>
                <span class="credential-dots">••••••••••••</span>
            </div>`;
        configuredCard.appendChild(credList);

        const reconnectBtn = document.createElement('button');
        reconnectBtn.className = 'auth-reconnect-btn';
        reconnectBtn.innerHTML = '<i class="fa-solid fa-arrows-rotate"></i> Reconnect';
        configuredCard.appendChild(reconnectBtn);
        wrapper.appendChild(configuredCard);

        const loginForm = document.createElement('div');
        loginForm.className = 'auth-login-form';
        if (isConfigured) loginForm.classList.add('hidden');

        const usernameInput = createInput('text', '', false, null, 'Jellyfin username');
        const passwordInput = createInput('password', '', false, null, 'Password');
        const loginButton = document.createElement('button');
        loginButton.className = 'discover-button';
        loginButton.innerHTML = '<i class="fa-solid fa-key"></i> Connect';

        loginForm.appendChild(createLabel('Username'));
        loginForm.appendChild(usernameInput);
        loginForm.appendChild(createLabel('Password'));
        loginForm.appendChild(passwordInput);
        loginForm.appendChild(loginButton);

        const cancelBtn = document.createElement('button');
        cancelBtn.className = 'auth-cancel-btn';
        cancelBtn.innerHTML = '<i class="fa-solid fa-xmark"></i> Cancel';
        cancelBtn.style.display = isConfigured ? '' : 'none';
        loginForm.appendChild(cancelBtn);

        wrapper.appendChild(loginForm);
        container.appendChild(wrapper);

        const showConfigured = () => {
            configuredCard.classList.remove('hidden');
            loginForm.classList.add('hidden');
        };
        const showLogin = () => {
            configuredCard.classList.add('hidden');
            loginForm.classList.remove('hidden');
        };

        reconnectBtn.addEventListener('click', showLogin);
        cancelBtn.addEventListener('click', showConfigured);
        loginButton.addEventListener('click', () => doLogin(usernameInput, passwordInput, loginButton, () => {
            setNestedValue(currentSettings, 'jellyfin.api_key', '***');
            setNestedValue(currentSettings, 'jellyfin.user_id', '***');
            cancelBtn.style.display = '';
            showConfigured();
        }));
    }

    function renderEmbyAuthConfig(container) {
        const isEnvControlled = Boolean(
            getNestedValue(currentOverrides, 'emby.api_key') ||
            getNestedValue(currentOverrides, 'emby.user_id')
        );

        if (isEnvControlled) {
            const wrapper = document.createElement('div');
            wrapper.className = 'emby-auth-wrapper';
            const overrideIndicator = document.createElement('div');
            overrideIndicator.className = 'env-override';
            overrideIndicator.textContent = 'Set by environment variable';
            wrapper.appendChild(overrideIndicator);
            container.appendChild(wrapper);
            return;
        }

        const savedApiKey = getNestedValue(currentSettings, 'emby.api_key') || '';
        const savedUserId = getNestedValue(currentSettings, 'emby.user_id') || '';
        const isConfigured = savedApiKey === '***' || savedUserId === '***';

        const wrapper = document.createElement('div');
        wrapper.className = 'auth-config-wrapper';

        const configuredCard = document.createElement('div');
        configuredCard.className = 'credentials-configured-card';
        if (!isConfigured) configuredCard.classList.add('hidden');

        const cardHeader = document.createElement('div');
        cardHeader.className = 'credentials-configured-header';
        cardHeader.innerHTML = '<i class="fa-solid fa-circle-check"></i> Credentials Configured';
        configuredCard.appendChild(cardHeader);

        const credList = document.createElement('div');
        credList.className = 'credentials-list';
        credList.innerHTML = `
            <div class="credential-row">
                <span class="credential-label">API Key</span>
                <span class="credential-dots">••••••••••••</span>
            </div>
            <div class="credential-row">
                <span class="credential-label">User ID</span>
                <span class="credential-dots">••••••••••••</span>
            </div>`;
        configuredCard.appendChild(credList);

        const reconnectBtn = document.createElement('button');
        reconnectBtn.className = 'auth-reconnect-btn';
        reconnectBtn.innerHTML = '<i class="fa-solid fa-arrows-rotate"></i> Reconnect';
        configuredCard.appendChild(reconnectBtn);
        wrapper.appendChild(configuredCard);

        const loginForm = document.createElement('div');
        loginForm.className = 'auth-login-form';
        if (isConfigured) loginForm.classList.add('hidden');

        const loginMethods = document.createElement('div');
        loginMethods.className = 'emby-login-methods';

        const connectButton = document.createElement('button');
        connectButton.className = 'discover-button';
        connectButton.innerHTML = '<i class="fa-solid fa-link"></i> Emby Connect';
        connectButton.addEventListener('click', () => showEmbyConnectDialog());

        const localButton = document.createElement('button');
        localButton.className = 'discover-button';
        localButton.innerHTML = '<i class="fa-solid fa-user"></i> Local Login';
        localButton.addEventListener('click', () => showEmbyLocalLoginDialog());

        loginMethods.appendChild(connectButton);
        loginMethods.appendChild(localButton);
        loginForm.appendChild(loginMethods);

        const cancelBtn = document.createElement('button');
        cancelBtn.className = 'auth-cancel-btn';
        cancelBtn.innerHTML = '<i class="fa-solid fa-xmark"></i> Cancel';
        cancelBtn.style.display = isConfigured ? '' : 'none';
        loginForm.appendChild(cancelBtn);

        wrapper.appendChild(loginForm);
        container.appendChild(wrapper);

        const showConfigured = () => {
            configuredCard.classList.remove('hidden');
            loginForm.classList.add('hidden');
        };
        const showLogin = () => {
            configuredCard.classList.add('hidden');
            loginForm.classList.remove('hidden');
        };

        reconnectBtn.addEventListener('click', showLogin);
        cancelBtn.addEventListener('click', showConfigured);
    }

    function showEmbyServerSelectionDialog(servers, connectUserId) {
    	const dialog = document.createElement('div');
    	dialog.className = 'trakt-confirm-dialog';

    	dialog.innerHTML = `
            <div class="dialog-content">
            	<h3><i class="fa-solid fa-server"></i> Select Connection Type</h3>
            	<div class="server-list">
                    ${servers.map(server => `
                    	<div class="server-group">
                            <div class="server-name">${server.name}</div>
                            <div class="connection-options">
                            	<button class="server-option" data-server='${JSON.stringify({
                                    ...server,
                                    url: server.local_url,
                                    access_key: server.access_key,
                                    name: server.name,
                                    id: server.id
                            	})}'>
                                     <i class="fa-solid fa-network-wired"></i>
                                    <div class="server-details">
                                    	<div class="connection-type">Local Network</div>
                                    	<div class="server-url">${server.local_url}</div>
                                    </div>
                            	</button>
                            	<button class="server-option" data-server='${JSON.stringify({
                               	    ...server,
                                    url: server.remote_url,
                                    access_key: server.access_key,
                                    name: server.name,
                                    id: server.id
                            	})}'>
                               	    <i class="fa-solid fa-globe"></i>
                                    <div class="server-details">
                                        <div class="connection-type">Remote Access (HTTPS)</div>
                                        <div class="server-url">${server.remote_url || 'N/A'}</div>
                                    </div>
                                </button>
                            </div>
                        </div>
                    `).join('')}
                </div>
                <div class="dialog-buttons">
                    <button class="cancel-button">Cancel</button>
                </div>
            </div>
        `;

        document.body.appendChild(dialog);

        dialog.querySelectorAll('.server-option').forEach(button => {
            button.addEventListener('click', async () => {
                const server = JSON.parse(button.dataset.server);
                const originalHtml = button.innerHTML; 
                try {
                    button.disabled = true;
                    button.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Connecting...';

                    const response = await fetch('/api/emby/connect/select_server', {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                            'X-CSRFToken': getCsrfToken() 
                        },
                        body: JSON.stringify({
                            server: server, 
                            connect_user_id: connectUserId 
                        })
                    });

                    const data = await response.json();
                    if (!response.ok || data.status !== 'success') { 
                        throw new Error(data.message || 'Failed to connect to server');
                    }

                    updateEmbyFields(data.server_url, data.api_key, data.user_id);
                    showSuccess('Successfully connected to Emby server');
                    dialog.remove();

                } catch (error) {
                    showError(error.message);
                    button.disabled = false;
                    button.innerHTML = originalHtml;
                }
            });
        });

        dialog.querySelector('.cancel-button').addEventListener('click', () => {
            dialog.remove();
        });
    }

    function showEmbyConnectDialog() {
    	const dialog = document.createElement('div');
    	dialog.className = 'trakt-confirm-dialog';

    	dialog.innerHTML = `
            <div class="dialog-content">
            	<h3><i class="fa-solid fa-link"></i> Connect with Emby Connect</h3>
            	<form id="emby-connect-form">
                    <div class="input-group">
                    	<label>Emby Connect Email</label>
                    	<input type="email" class="setting-input" id="emby-username" required>
                    </div>
                    <div class="input-group">
                    	<label>Password</label>
                    	<input type="password" class="setting-input" id="emby-password" required>
                    </div>
                    <div class="dialog-buttons">
                    	<button type="button" class="cancel-button">Cancel</button>
                    	<button type="submit" class="submit-button">Connect</button>
                    </div>
            	</form>
            </div>
    	`;

    	document.body.appendChild(dialog);

    	const form = dialog.querySelector('#emby-connect-form');
    	const submitButton = form.querySelector('.submit-button');

    	form.addEventListener('submit', async (e) => {
            e.preventDefault();
            submitButton.disabled = true;
            submitButton.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Connecting...';

            try {
            	const response = await fetch('/api/emby/connect/auth', {
                    method: 'POST',
                    headers: {
                    	'Content-Type': 'application/json',
                        'X-CSRFToken': getCsrfToken() 
                    },
                    body: JSON.stringify({
                    	username: form.querySelector('#emby-username').value,
                    	password: form.querySelector('#emby-password').value
                    })
            	});

            	const data = await response.json();
            	if (!response.ok) {
                    throw new Error(data.error || 'Failed to authenticate with Emby Connect');
            	}

            	if (data.status === 'servers_available') {
                    dialog.remove();
                    showEmbyServerSelectionDialog(data.servers, data.connect_user_id);
            	} else {
                    throw new Error('Unexpected response from server');
            	}
            } catch (error) {
            	showError(error.message);
            	submitButton.disabled = false;
            	submitButton.innerHTML = 'Connect';
            }
    	});

    	dialog.querySelector('.cancel-button').addEventListener('click', () => {
            dialog.remove();
    	});
    }

    function showEmbyLocalLoginDialog() {
    	const dialog = document.createElement('div');
    	dialog.className = 'trakt-confirm-dialog';

    	dialog.innerHTML = `
            <div class="dialog-content">
            	<h3><i class="fa-solid fa-user"></i> Local Login</h3>
            	<form id="emby-local-form">
                    <div class="input-group">
                    	<label>Username</label>
                    	<input type="text" class="setting-input" id="emby-local-username" required>
                    </div>
                    <div class="input-group">
                    	<label>Password</label>
                    	<input type="password" class="setting-input" id="emby-local-password" required>
                    </div>
                    <div class="dialog-buttons">
                    	<button type="button" class="cancel-button">Cancel</button>
                    	<button type="submit" class="submit-button">Login</button>
                    </div>
            	</form>
            </div>
    	`;

    	document.body.appendChild(dialog);

    	const form = dialog.querySelector('#emby-local-form');
    	const submitButton = form.querySelector('.submit-button');

    	form.addEventListener('submit', async (e) => {
    	       e.preventDefault();
    	       submitButton.disabled = true;
    	       submitButton.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Logging in...';

    	       const serverUrl = getNestedValue(currentSettings, 'emby.url') || '';

    	       try {
    	       	const response = await fetch('/api/settings/emby/authenticate', {
            	       method: 'POST',
            	       headers: {
            	       	'Content-Type': 'application/json',
            	           'X-CSRFToken': getCsrfToken()
            	       },
            	       body: JSON.stringify({
            	       	url: serverUrl,
            	       	username: form.querySelector('#emby-local-username').value,
            	       	password: form.querySelector('#emby-local-password').value
            	       })
            	});

            	const data = await response.json();
            	if (!response.ok || !data.success) { 
            	       throw new Error(data.message || 'Failed to authenticate');
            	}

            	updateEmbyFields(serverUrl, data.api_key, data.user_id);
            	showSuccess('Successfully logged in to Emby');
            	dialog.remove();

            } catch (error) {
            	showError(error.message);
            	submitButton.disabled = false;
            	submitButton.innerHTML = 'Login';
            }
    	});

    	dialog.querySelector('.cancel-button').addEventListener('click', () => {
            dialog.remove();
    	});
    }

    function getConnectionOptions(server) {
    	const options = [];

    	if (server.LocalAddress) {
            options.push({
            	type: 'local',
            	name: 'Local Network',
            	url: server.LocalAddress,
            	description: 'Best performance on your home network'
            });
    	}

    	if (server.ConnectAddress) {
            options.push({
            	type: 'connect',
            	name: 'Emby Connect',
            	url: server.ConnectAddress,
            	description: 'Recommended for most users'
            });
    	}

    	const remoteUrl = server.ExternalDomain || server.RemoteAddress;
    	if (remoteUrl) {
            const isDomain = /^[a-zA-Z0-9][a-zA-Z0-9-]{1,61}[a-zA-Z0-9]\.[a-zA-Z]{2,}/.test(remoteUrl);
            options.push({
            	type: 'remote',
            	name: 'Remote Access',
            	url: remoteUrl,
            	description: isDomain ?
                    'Custom domain access' :
                    'Direct IP access (requires static IP)',
            	warning: !isDomain ?
                    'Warning: IP-based access may be unreliable with dynamic IPs' :
                    null
            });
    	}

    	return options;
    }

    function updateEmbyFields(url, apiKey, userId) {
    	Promise.all([
            handleSettingChange('emby.url', url, true),
            handleSettingChange('emby.api_key', apiKey, true),
            handleSettingChange('emby.user_id', userId, true)
    	]).then(() => {
            setNestedValue(currentSettings, 'emby.url', url);
            setNestedValue(currentSettings, 'emby.api_key', '***');
            setNestedValue(currentSettings, 'emby.user_id', '***');

            const currentTab = document.querySelector('.tab.active');
            if (currentTab) {
            	loadTabContent(currentTab.dataset.tab);
            }
    	});
    }

    function createLabel(text) {
        const label = document.createElement('label');
        label.textContent = text;
        return label;
    }

    function renderPlexUserSelector(container) {
        const wrapper = document.createElement('div');
        wrapper.className = 'user-selector-wrapper';

        const isEnvControlled = Boolean(
            getNestedValue(currentOverrides, 'features.poster_users.plex')
        );

        if (isEnvControlled) {
            const overrideIndicator = document.createElement('div');
            overrideIndicator.className = 'env-override';
            overrideIndicator.textContent = 'Set by environment variable';
            wrapper.appendChild(overrideIndicator);
        } else {
            const inputGroup = document.createElement('div');
            inputGroup.className = 'input-group';

            const manualInput = createInput(
                'text',
                getNestedValue(currentSettings, 'features.poster_users.plex'),
                false,
                (value) => handleSettingChange('features.poster_users.plex', value),
                'Comma-separated usernames'
            );
            inputGroup.appendChild(manualInput);

            const fetchButton = document.createElement('button');
            fetchButton.className = 'discover-button';
            fetchButton.innerHTML = '<i class="fa-solid fa-users"></i> Fetch Users';

            fetchButton.addEventListener('click', async () => {
                const csrfToken = getCsrfToken(); 
                if (!csrfToken) {
                    showError("CSRF Token missing. Please refresh the page.");
                    return; 
                }
                try {
                    const plexUrl = getNestedValue(currentSettings, 'plex.url');
                    const plexToken = getNestedValue(currentSettings, 'plex.token');

                    if (!plexUrl || !plexToken) {
                        showError('Please configure Plex URL and token first');
                        return;
                    }

                    fetchButton.disabled = true;
                    fetchButton.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Fetching...';

                    const response = await fetch('/api/plex/users', {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                            'X-CSRFToken': csrfToken 
                        },
                        body: JSON.stringify({
                            plex_url: plexUrl,
                            plex_token: plexToken,
                            csrf_token: csrfToken 
                        })
                    });

                    if (!response.ok) {
                        throw new Error('Failed to fetch users');
                    }

                    const data = await response.json();
                    showUserSelectionDialog(data.users, 'plex', manualInput);

                } catch (error) {
                    showError(error.message);
                } finally {
                    fetchButton.disabled = false;
                    fetchButton.innerHTML = '<i class="fa-solid fa-users"></i> Fetch Users';
                }
            });

            wrapper.appendChild(inputGroup);
            wrapper.appendChild(fetchButton);
        }

        container.appendChild(wrapper);
    }

    function renderJellyfinUserSelector(container) {
        const wrapper = document.createElement('div');
        wrapper.className = 'user-selector-wrapper';

        const isEnvControlled = Boolean(
            getNestedValue(currentOverrides, 'features.poster_users.jellyfin')
        );

        if (isEnvControlled) {
            const overrideIndicator = document.createElement('div');
            overrideIndicator.className = 'env-override';
            overrideIndicator.textContent = 'Set by environment variable';
            wrapper.appendChild(overrideIndicator);
        } else {
            const inputGroup = document.createElement('div');
            inputGroup.className = 'input-group';

            const manualInput = createInput(
                'text',
                getNestedValue(currentSettings, 'features.poster_users.jellyfin'),
                false,
                (value) => handleSettingChange('features.poster_users.jellyfin', value),
                'Comma-separated usernames'
            );
            inputGroup.appendChild(manualInput);

            const fetchButton = document.createElement('button');
            fetchButton.className = 'discover-button';
            fetchButton.innerHTML = '<i class="fa-solid fa-users"></i> Fetch Users';

            fetchButton.addEventListener('click', async () => {
                try {
                    const jellyfinUrl = getNestedValue(currentSettings, 'jellyfin.url');
                    const jellyfinApiKey = getNestedValue(currentSettings, 'jellyfin.api_key');

                    if (!jellyfinUrl || !jellyfinApiKey) {
                        showError('Please configure Jellyfin URL and API key first');
                        return;
                    }

                    fetchButton.disabled = true;
                    fetchButton.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Fetching...';

                    const response = await fetch('/api/jellyfin/users', {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                            'X-CSRFToken': getCsrfToken() 
                        },
                        body: JSON.stringify({
                            jellyfin_url: jellyfinUrl,
                            api_key: jellyfinApiKey
                        })
                    });

                    if (!response.ok) {
                        throw new Error('Failed to fetch users');
                    }

                    const data = await response.json();
                    showUserSelectionDialog(data.users, 'jellyfin', manualInput);

                } catch (error) {
                    showError(error.message);
                } finally {
                    fetchButton.disabled = false;
                    fetchButton.innerHTML = '<i class="fa-solid fa-users"></i> Fetch Users';
                }
            });

            wrapper.appendChild(inputGroup);
            wrapper.appendChild(fetchButton);
        }

        container.appendChild(wrapper);
    }

    function renderEmbyUserSelector(container) {
    	const wrapper = document.createElement('div');
    	wrapper.className = 'user-selector-wrapper';

    	const isEnvControlled = Boolean(
            getNestedValue(currentOverrides, 'features.poster_users.emby')
    	);

    	if (isEnvControlled) {
            const overrideIndicator = document.createElement('div');
            overrideIndicator.className = 'env-override';
            overrideIndicator.textContent = 'Set by environment variable';
            wrapper.appendChild(overrideIndicator);
    	} else {
            const inputGroup = document.createElement('div');
            inputGroup.className = 'input-group';

            const manualInput = createInput(
            	'text',
            	getNestedValue(currentSettings, 'features.poster_users.emby'),
            	false,
            	(value) => handleSettingChange('features.poster_users.emby', value),
            	'Comma-separated usernames'
            );
            inputGroup.appendChild(manualInput);

            const fetchButton = document.createElement('button');
            fetchButton.className = 'discover-button';
            fetchButton.innerHTML = '<i class="fa-solid fa-users"></i> Fetch Users';

            fetchButton.addEventListener('click', async () => {
            	try {
                    const embyUrl = getNestedValue(currentSettings, 'emby.url');
                    const embyApiKey = getNestedValue(currentSettings, 'emby.api_key');

                    if (!embyUrl || !embyApiKey) {
                    	showError('Please configure Emby URL and API key first');
                    	return;
                    }

                    fetchButton.disabled = true;
                    fetchButton.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Fetching...';

                    const response = await fetch('/api/emby/users', {
                    	method: 'POST',
                    	headers: {
                            'Content-Type': 'application/json',
                            'X-CSRFToken': getCsrfToken() 
                    	},
                        body: JSON.stringify({
                       	    emby_url: embyUrl,
                            api_key: embyApiKey
                    	})
                    });

                    if (!response.ok) {
                    	throw new Error('Failed to fetch users');
                    }

                    const data = await response.json();
                    showUserSelectionDialog(data.users, 'emby', manualInput);

            	} catch (error) {
                    showError(error.message);
            	} finally {
                    fetchButton.disabled = false;
                    fetchButton.innerHTML = '<i class="fa-solid fa-users"></i> Fetch Users';
            	}
            });

            wrapper.appendChild(inputGroup);
            wrapper.appendChild(fetchButton);
    	}

        container.appendChild(wrapper);
    }

    async function showUserSelectionDialog(users, service, inputElement) {
        if (!Array.isArray(users)) {
             console.error("showUserSelectionDialog called with invalid users data:", users);
             showError("Failed to display user selection dialog: Invalid user data.");
             return;
        }

    	const dialog = document.createElement('div');
    	dialog.className = 'trakt-confirm-dialog';

    	const currentUsers = inputElement.value.split(',').map(u => u.trim());

    	dialog.innerHTML = `
            <div class="dialog-content">
            	<h3><i class="fa-solid fa-users"></i> Select ${service.charAt(0).toUpperCase() + service.slice(1)} Users</h3>
            	<div class="user-select">
                    ${users.map(user => {
                        let displayName;
                        if (typeof user === 'string' && user.trim() !== '') {
                            displayName = user;
                        } else if (user && typeof user.username === 'string' && user.username.trim() !== '') {
                            displayName = user.username;
                        } else if (user && typeof user.Name === 'string' && user.Name.trim() !== '') {
                            displayName = user.Name;
                        } else if (user && user.Id) {
                            displayName = `${service.charAt(0).toUpperCase() + service.slice(1)} User (ID: ${user.Id})`;
                        } else {
                            displayName = 'Invalid User';
                        }

                        const isChecked = currentUsers.includes(displayName);
                        return `
                            <label class="user-option">
                                <input type="checkbox" value="${displayName}" ${isChecked ? 'checked' : ''}>
                                <span>${displayName}</span>
                            </label>
                        `;
                    }).join('')}
            	</div>
            	<div class="dialog-buttons">
                    <button class="cancel-button">Cancel</button>
                    <button class="submit-button">Save Selection</button>
            	</div>
            </div>
    	`;

    	document.body.appendChild(dialog);

    	dialog.querySelector('.submit-button').addEventListener('click', async () => {
            const selectedUsers = Array.from(dialog.querySelectorAll('input[type="checkbox"]:checked'))
            	.map(cb => cb.value);

            await handleSettingChange(`features.poster_users.${service}`, selectedUsers.join(','));
            inputElement.value = selectedUsers.join(',');
            dialog.remove();
    	});

    	dialog.querySelector('.cancel-button').addEventListener('click', () => {
            dialog.remove();
    	});
    }

    function renderTimezoneFieldWithButton(container) {
    	const wrapper = document.createElement('div');
    	wrapper.className = 'timezone-field-wrapper';

    	const isEnvControlled = Boolean(
            getNestedValue(currentOverrides, 'features.timezone')
    	);

    	if (isEnvControlled) {
            const overrideIndicator = document.createElement('div');
            overrideIndicator.className = 'env-override';
            overrideIndicator.textContent = 'Set by environment variable';
            wrapper.appendChild(overrideIndicator);
    	} else {
            const inputGroup = document.createElement('div');
            inputGroup.className = 'input-group';

            const timezoneInput = createInput(
                'text',
                getNestedValue(currentSettings, 'features.timezone'),
                false,
                (value) => handleSettingChange('features.timezone', value),
                'Enter timezone (e.g., Europe/Berlin)'
            );

            inputGroup.appendChild(timezoneInput);

            const searchButton = document.createElement('button');
            searchButton.className = 'discover-button';
            searchButton.innerHTML = '<i class="fa-solid fa-search"></i> Search Timezone';

            searchButton.addEventListener('click', () => {
            	showTimezoneSelectionDialog(timezoneInput);
            });

            wrapper.appendChild(inputGroup);
            wrapper.appendChild(searchButton);
        }

        container.appendChild(wrapper);
    }

    function showTimezoneSelectionDialog(inputElement) {
    	const dialog = document.createElement('div');
    	dialog.className = 'trakt-confirm-dialog'; 

    	const timezones = Intl.supportedValuesOf('timeZone');

    	dialog.innerHTML = `
            <div class="dialog-content">
                <h3><i class="fa-solid fa-globe"></i> Select Timezone</h3>
                <div class="timezone-dialog">
                    <input type="text" class="setting-input timezone-search" placeholder="Search timezones...">
                    <div class="timezone-list">
                        <!-- Timezone options will be inserted here -->
                    </div>
                </div>
                <div class="dialog-buttons">
                    <button class="cancel-button">Cancel</button>
                </div>
            </div>
        `;

    	document.body.appendChild(dialog);

    	const searchInput = dialog.querySelector('.timezone-search');
    	const timezoneList = dialog.querySelector('.timezone-list');

    	function renderTimezones(filter = '') {
            timezoneList.innerHTML = ''; 
            const filteredTimezones = timezones.filter(tz =>
            	tz.toLowerCase().includes(filter.toLowerCase())
            );

            const currentValue = inputElement.value;

            filteredTimezones.forEach(tz => {
            	const option = document.createElement('div');
            	option.className = 'timezone-option';
            	if (tz === currentValue) {
                    option.classList.add('selected');
            	}
            	option.textContent = tz;
            	option.addEventListener('click', () => {
                    inputElement.value = tz;
                    inputElement.dispatchEvent(new Event('input'));
                    handleSettingChange('features.timezone', tz);
                    dialog.remove();
            	});
                timezoneList.appendChild(option);
            });
        }

        renderTimezones();

        searchInput.addEventListener('input', (e) => {
            renderTimezones(e.target.value);
    	});

    	dialog.querySelector('.cancel-button').addEventListener('click', () => {
            dialog.remove();
        });
    }

    function renderPreferredUserSelector(container) {
    	const wrapper = document.createElement('div');
    	wrapper.className = 'preferred-user-wrapper';

    	const isPreferredMode = getNestedValue(currentSettings, 'features.poster_display.mode') === 'preferred_user';

    	if (!isPreferredMode) {
            const notice = document.createElement('div');
            notice.className = 'setting-description';
            notice.textContent = 'Enable "Preferred User" mode to select a preferred user.';
            wrapper.appendChild(notice);
            container.appendChild(wrapper);
            return;
    	}

    	const isEnvControlled = Boolean(
      	getNestedValue(currentOverrides, 'features.poster_display.preferred_user')
    	);

    	if (isEnvControlled) {
            const overrideIndicator = document.createElement('div');
            overrideIndicator.className = 'env-override';
            overrideIndicator.textContent = 'Set by environment variable';
            wrapper.appendChild(overrideIndicator);
    	}

    	const allUsers = [];
    	['plex', 'jellyfin', 'emby'].forEach(service => {
            let serviceUsers = getNestedValue(currentSettings, `features.poster_users.${service}`);
            if (typeof serviceUsers === 'string') {
            	serviceUsers = serviceUsers
                    .split(',')
                    .map(u => u.trim())
                    .filter(Boolean);
            }
            if (Array.isArray(serviceUsers)) {
            	serviceUsers.forEach(user => {
                    allUsers.push({ username: user, service });
            	});
            }
    	});

    	const serviceGroup = document.createElement('div');
    	serviceGroup.className = 'input-group';

    	const select = document.createElement('select');
    	select.className = 'setting-input';
    	select.disabled = isEnvControlled;

    	const emptyOption = document.createElement('option');
    	emptyOption.value = '';
    	emptyOption.textContent = '-- Select Preferred User --';
    	select.appendChild(emptyOption);

    	const currentPreferred = getNestedValue(currentSettings, 'features.poster_display.preferred_user');

    	allUsers.forEach(user => {
            const option = document.createElement('option');
            const serviceName = user.service.charAt(0).toUpperCase() + user.service.slice(1);

            option.value = JSON.stringify({ username: user.username, service: user.service });
            option.textContent = `${user.username} (${serviceName})`;

            if (
            	currentPreferred &&
            	user.username === currentPreferred.username &&
            	user.service === currentPreferred.service
            ) {
            	option.selected = true;
            }

            select.appendChild(option);
    	});

    	if (!isEnvControlled) {
            select.addEventListener('change', (e) => {
            	const value = e.target.value ? JSON.parse(e.target.value) : null;
            	handleSettingChange('features.poster_display.preferred_user', value);
            });
    	}

    	serviceGroup.appendChild(select);
    	wrapper.appendChild(serviceGroup);
    	container.appendChild(wrapper);
    }

    function renderUserManagement(container) {
    	const wrapper = document.createElement('div');
    	wrapper.className = 'user-management-wrapper';

        const authEnabled = getNestedValue(currentSettings, 'auth.enabled');

        if (!authEnabled) {
            const notice = document.createElement('div');
            notice.className = 'setting-description';
            notice.innerHTML = '<i class="fa-solid fa-info-circle"></i> Please enable Authentication to manage users.';
            wrapper.appendChild(notice);
        } else {
            const usersUI = document.createElement('div');
            usersUI.className = 'users-container';

            const userList = document.createElement('div');
            userList.className = 'user-list';
            userList.innerHTML = '<div class="loading-users">Loading users...</div>';

            fetchUsers(userList);

            usersUI.appendChild(userList);

            const addManagedUserButton = document.createElement('button');
            addManagedUserButton.id = 'add-managed-user-btn';
            addManagedUserButton.className = 'discover-button';
            addManagedUserButton.innerHTML = '<i class="fa-solid fa-user-plus"></i> Add Managed User';
            addManagedUserButton.addEventListener('click', () => {
                if (typeof window.openAddManagedUserModal === 'function') {
                    window.openAddManagedUserModal();
                } else {
                    console.error('Function window.openAddManagedUserModal not found. Ensure settings_managed_users.js is loaded correctly before settings.js tries to use it.');
                    if(typeof showError === 'function') {
                        showError('Could not open the Add Managed User dialog. Please ensure all scripts loaded correctly or try refreshing the page.');
                    } else {
                        alert('Could not open the Add Managed User dialog. Please ensure all scripts loaded correctly or try refreshing the page.');
                    }
                }
            });

            const buttonContainer = document.createElement('div');
            buttonContainer.style.marginTop = '20px';
            buttonContainer.appendChild(addManagedUserButton);
            usersUI.appendChild(buttonContainer);
            wrapper.appendChild(usersUI);
        }
    	container.appendChild(wrapper);
    }

    function fetchUsers(container) {
        Promise.all([
            fetch('/api/auth/users').then(res => {
                if (!res.ok) throw new Error(`Failed to fetch regular users: ${res.statusText}`);
                return res.json();
            }),
            fetch('/api/settings/managed_users').then(res => {
                if (!res.ok) throw new Error(`Failed to fetch managed users: ${res.statusText}`);
                return res.json();
            })
        ])
        .then(([regularUsers, managedUsersData]) => {
            const formattedRegularUsers = regularUsers.map(user => ({
                ...user,
                userType: 'regular'
            }));

            const formattedManagedUsers = Object.entries(managedUsersData).map(([username, data]) => ({
                internal_username: username,
                display_username: username,
                plex_user_id: data.plex_user_id,
                created_at: data.created_at,
                last_login: data.last_login,
                userType: 'managed',
                is_admin: false,
                service_type: 'plex',
                display_role: 'Managed User'
            }));

            const combinedUsers = [...formattedRegularUsers, ...formattedManagedUsers];

            renderUserList(container, combinedUsers);
        })
        .catch(error => {
            console.error('Error fetching users:', error);
            	container.innerHTML = `
                    <div class="error-message">
                    	<i class="fa-solid fa-exclamation-circle"></i>
                    	Failed to load users
                    </div>
            	`;
            });
    }

    function renderUserList(container, userList) { 
    	if (userList.length === 0) { 
            container.innerHTML = '<div class="no-users">No users found</div>';
            return;
    	}
    
    	const usersList = document.createElement('div');
    	usersList.className = 'users-list';
    
    	userList.forEach(user => {
            const internalUsername = user.internal_username;
            const displayUsername = user.display_username;
            const userData = user;
            const userType = user.userType;

            const userItem = document.createElement('div');
            userItem.className = 'user-item';

            const userInfo = document.createElement('div');
            userInfo.className = 'user-info';

            const userName = document.createElement('div');
            userName.className = 'user-name';

            const serviceType = userData.service_type || (userType === 'managed' ? 'plex' : 'local');
            const serviceTypeDisplay = serviceType.charAt(0).toUpperCase() + serviceType.slice(1);
            const displayRole = userData.display_role || (userType === 'managed' ? 'Managed User' : 'User');
            const isAdminFlag = userData.is_admin || false;

            let roleClass = displayRole.toLowerCase().replace(/[^a-z0-9]/g, '-');

            userName.innerHTML = `
                <span>${displayUsername}</span>
                <span class="role-badge ${roleClass}">${displayRole}</span>
                <span class="service-type-badge ${serviceType}">${serviceTypeDisplay}</span>
            `;

            const userMeta = document.createElement('div');
            userMeta.className = 'user-meta';
            let metaHTML = `<span>Created: ${formatDate(userData.created_at)}</span>`;
            if (userData.last_login) {
                metaHTML += `<span>Last login: ${formatDate(userData.last_login)}</span>`;
            }
            if (userType === 'managed' && userData.plex_user_id) {
                metaHTML += `<span>Plex User ID: ${userData.plex_user_id}</span>`;
            }
            userMeta.innerHTML = metaHTML;


            userInfo.appendChild(userName);
            userInfo.appendChild(userMeta);

            const userActions = document.createElement('div');
            userActions.className = 'user-actions';

            if ((userType === 'regular' && serviceType === 'local') || userType === 'managed') {
                const resetPasswordButton = document.createElement('button');
                resetPasswordButton.className = 'user-action';
                resetPasswordButton.innerHTML = '<i class="fa-solid fa-key"></i>';
                resetPasswordButton.title = 'Reset Password';
                resetPasswordButton.addEventListener('click', () => showResetPasswordModal(internalUsername));
                userActions.appendChild(resetPasswordButton);
            }

            const isLastAdmin = userType === 'regular' && serviceType === 'local' && isAdminFlag && userList.filter(u => u.userType === 'regular' && u.is_admin).length === 1;

            if (!isLastAdmin) {
                const deleteButton = document.createElement('button');
                deleteButton.className = 'user-action delete';
                deleteButton.innerHTML = '<i class="fa-solid fa-trash"></i>';
                deleteButton.title = 'Delete User';
                if (userType === 'managed') {
                    deleteButton.addEventListener('click', () => showDeleteManagedUserModal(internalUsername));
                } else {
                    deleteButton.addEventListener('click', () => showDeleteUserModal(internalUsername, isAdminFlag));
                }
                userActions.appendChild(deleteButton);
            }

            userItem.appendChild(userInfo);
            userItem.appendChild(userActions);

            usersList.appendChild(userItem);
    	});

    	container.innerHTML = '';
    	container.appendChild(usersList);
    }

    function formatDate(dateString) {
    	try {
            const date = new Date(dateString);
            return date.toLocaleString();
    	} catch (e) {
            return dateString;
    	}
    }

    function showAddUserModal() {
        showMessage('Adding new local users is disabled. Only the admin account is allowed.');
    }

    function showResetPasswordModal(internalUsername) { 
    	const modal = document.createElement('div');
    	modal.className = 'settings-modal'; 
    
    	modal.innerHTML = `
            <div class="dialog-content">
                <h3><i class="fa-solid fa-key"></i> Reset Password</h3>
                <p>Set a new password for user: <strong>${internalUsername}</strong></p> <!-- Display internal name here, as it's the one being acted upon -->
            
            	<form id="reset-password-form">
                    <div class="error-message" id="reset-password-error" style="display: none;"></div>
                
                    <div class="input-group">
                    	<label for="reset-password">New Password</label>
                    	<input type="password" id="reset-password" class="setting-input" required minlength="8">
                    </div>

                    <div class="input-group">
                    	<label for="confirm-reset-password">Confirm New Password</label>
                    	<input type="password" id="confirm-reset-password" class="setting-input" required minlength="8"> <!-- Add setting-input class -->
                    </div>
                
                    <div class="dialog-buttons">
                    	<button type="button" class="cancel-button">Cancel</button>
                    	<button type="submit" class="submit-button">Reset Password</button>
                    </div>
            	</form>
            </div>
    	`;
    
   	document.body.appendChild(modal);
    
    	modal.querySelector('#reset-password-form').addEventListener('submit', (e) => {
            e.preventDefault();
        
            const password = document.getElementById('reset-password').value;
            const confirmPassword = document.getElementById('confirm-reset-password').value;
        
            if (password !== confirmPassword) {
            	const errorElement = document.getElementById('reset-password-error');
            	errorElement.textContent = 'Passwords do not match';
            	errorElement.style.display = 'block';
            	return;
            }
        
            fetch(`/api/auth/admin/change-password/${internalUsername}`, { 
            	method: 'POST',
            	headers: {
                    'Content-Type': 'application/json',
                    'X-CSRFToken': getCsrfToken() 
            	},
            	body: JSON.stringify({
                    password
            	})
            })
            .then(response => response.json())
            .then(data => {
            	if (data.success) {
                    modal.remove();
                
                    showMessage('Password reset successfully');
            	} else {
                    const errorElement = document.getElementById('reset-password-error');
                    errorElement.textContent = data.message;
                    errorElement.style.display = 'block';
            	}
            })
            .catch(error => {
            	console.error('Error resetting password:', error);
            	const errorElement = document.getElementById('reset-password-error');
            	errorElement.textContent = 'An error occurred. Please try again.';
            	errorElement.style.display = 'block';
            });
        });
    
        modal.querySelector('.cancel-button').addEventListener('click', () => {
            modal.remove();
    	});
    
    	modal.addEventListener('click', (e) => {
            if (e.target === modal) {
            	modal.remove();
            }
    	});
    }

    function showDeleteUserModal(internalUsername, isAdminFlag) { 
    	const modal = document.createElement('div');
    	modal.className = 'trakt-confirm-dialog';
    
    	modal.innerHTML = `
            <div class="dialog-content">
            	<h3><i class="fa-solid fa-trash"></i> Delete User</h3>
            	<p>Are you sure you want to delete the user: <strong>${internalUsername}</strong>?</p> <!-- Display internal name here, as it's the one being acted upon -->
            	${isAdminFlag ? '<p class="warning"><i class="fa-solid fa-exclamation-triangle"></i> Warning: This user has admin privileges.</p>' : ''} <!-- Use actual admin flag for warning -->
            	<div class="dialog-buttons">
                    <button type="button" class="cancel-button">Cancel</button>
                    <button type="button" class="delete-button">Delete User</button>
            	</div>
            </div>
    	`;
    
    	document.body.appendChild(modal);
    
    	modal.querySelector('.delete-button').addEventListener('click', () => {
            fetch(`/api/auth/users/${internalUsername}`, { 
            	method: 'DELETE',
                headers: {
                    'X-CSRFToken': getCsrfToken() 
                }
            })
            .then(response => response.json())
            .then(data => {
            	if (data.success) {
                    modal.remove();
                
                    showMessage(`User ${internalUsername} deleted successfully`); 
                
                    const userList = document.querySelector('.user-list');
                    if (userList) {
                    	fetchUsers(userList);
                    }
            	} else {
                    modal.innerHTML = `
                    	<div class="dialog-content">
                            <h3><i class="fa-solid fa-exclamation-circle"></i> Error</h3>
                            <p>${data.message}</p>
                            <div class="dialog-buttons">
                            	<button type="button" class="ok-button">OK</button>
                            </div>
                    	</div>
                    `;
                
                    modal.querySelector('.ok-button').addEventListener('click', () => {
                    	modal.remove();
                    });
            	}
            })
            .catch(error => {
            	console.error('Error deleting user:', error);
            	modal.innerHTML = `
                    <div class="dialog-content">
                    	<h3><i class="fa-solid fa-exclamation-circle"></i> Error</h3>
                    	<p>An error occurred. Please try again.</p>
                    	<div class="dialog-buttons">
                            <button type="button" class="ok-button">OK</button>
                    	</div>
                    </div>
            	`;
            
            	modal.querySelector('.ok-button').addEventListener('click', () => {
                    modal.remove();
            	})
            	.catch(error => {
            	    console.error('Error fetching user list for delete confirmation:', error);
            	    showError('Could not fetch user details to confirm deletion.');
            	});
            });
    	});
    
    	modal.querySelector('.cancel-button').addEventListener('click', () => {
            modal.remove();
        });
    
    	modal.addEventListener('click', (e) => {
            if (e.target === modal) {
            	modal.remove();
            }
    	});
    }

    function showDeleteManagedUserModal(username) {
        const modal = document.createElement('div');
        modal.className = 'trakt-confirm-dialog';

        modal.innerHTML = `
            <div class="dialog-content">
                <h3><i class="fa-solid fa-trash"></i> Delete Managed User</h3>
                <p>Are you sure you want to delete the managed user: <strong>${username}</strong>?</p>
                <p>This will remove their PIN login access.</p>
                <div class="dialog-buttons">
                    <button type="button" class="cancel-button">Cancel</button>
                    <button type="button" class="delete-button">Delete User</button>
                </div>
            </div>
        `;

        document.body.appendChild(modal);

        modal.querySelector('.delete-button').addEventListener('click', () => {
            fetch(`/api/settings/managed_users/${username}`, {
                method: 'DELETE',
                headers: {
                    'X-CSRFToken': getCsrfToken()
                }
            })
            .then(response => {
                 if (!response.ok) {
                     return response.json().catch(() => {
                         throw new Error(response.statusText || `HTTP error! status: ${response.status}`);
                     }).then(errData => {
                         throw new Error(errData.message || errData.error || `HTTP error! status: ${response.status}`);
                     });
                 }
                 return response.text().then(text => text ? JSON.parse(text) : { success: true, message: 'User deleted successfully' });
            })
            .then(data => {
                if (data.success !== false) {
                    modal.remove();
                    showMessage(`Managed user ${username} deleted successfully`);
                    const userListContainer = document.querySelector('.user-list');
                    if (userListContainer) {
                        fetchUsers(userListContainer);
                    }
                } else {
                    throw new Error(data.message || 'Failed to delete managed user');
                }
            })
            .catch(error => {
                console.error('Error deleting managed user:', error);
                modal.innerHTML = `
                    <div class="dialog-content">
                        <h3><i class="fa-solid fa-exclamation-circle"></i> Error</h3>
                        <p>${error.message || 'An error occurred. Please try again.'}</p>
                        <div class="dialog-buttons">
                            <button type="button" class="ok-button">OK</button>
                        </div>
                    </div>
                `;
                modal.querySelector('.ok-button').addEventListener('click', () => modal.remove());
            });
        });

        modal.querySelector('.cancel-button').addEventListener('click', () => {
            modal.remove();
        });

        modal.addEventListener('click', (e) => {
            if (e.target === modal) {
                modal.remove();
            }
        });
    }

    document.addEventListener('managedUserAdded', () => {
        console.log('Caught managedUserAdded event, refreshing user list...');
        const userListContainer = document.querySelector('.user-management-wrapper .users-container .user-list');
        if (userListContainer) {
            fetchUsers(userListContainer);
        } else {
            console.log('User list container not found when managedUserAdded event was caught (Auth tab likely not active).');
        }
    });

    function renderCacheAdmin(container) {
        const wrapper = document.createElement('div');
        wrapper.className = 'cache-admin-wrapper';

        async function loadCacheData() {
            wrapper.innerHTML = '<div class="loading-users" style="text-align:center;padding:20px;"><i class="fa-solid fa-spinner fa-spin"></i> Loading cache stats...</div>';
            try {
                const resp = await fetch('/api/user_cache/stats');
                if (!resp.ok) throw new Error('Failed to load cache stats');
                const data = await resp.json();
                renderCacheData(data);
            } catch (err) {
                wrapper.innerHTML = `<div class="error-message">${err.message}</div>`;
            }
        }

        function renderCacheData(data) {
            wrapper.innerHTML = '';

            const globalSection = document.createElement('div');
            globalSection.className = 'cache-admin-section';
            const globalTitle = document.createElement('h4');
            globalTitle.className = 'cache-section-title';
            globalTitle.textContent = 'Global Caches';
            globalSection.appendChild(globalTitle);

            const globalStats = data.global_cache ? data.global_cache.stats : null;
            const services = ['plex', 'jellyfin', 'emby'].filter(name =>
                globalStats?.[name] && (globalStats[name].configured !== false || globalStats[name].cache_exists));
            const explanation = document.createElement('p');
            explanation.className = 'setting-description cache-explanation';
            explanation.textContent = 'Cinema and Modern share the same Plex movie files. Jellyfin and Emby load a separate list for each viewer and reuse it for up to 90 seconds. Collections builds its own list when you open it.';
            globalSection.appendChild(explanation);

            if (services.length === 0) {
                const empty = document.createElement('p');
                empty.className = 'setting-description';
                empty.textContent = 'No global cache data found.';
                globalSection.appendChild(empty);
            } else {
                const grid = document.createElement('div');
                grid.className = 'cache-service-grid';
                for (const service of services) {
                    grid.appendChild(createGlobalServiceCard(service, globalStats[service]));
                }
                globalSection.appendChild(grid);

                const globalActions = document.createElement('div');
                globalActions.className = 'cache-admin-actions';

                const refreshAllBtn = document.createElement('button');
                refreshAllBtn.className = 'discover-button';
                refreshAllBtn.innerHTML = '<i class="fa-solid fa-rotate"></i> Refresh All';
                const ready = services.filter(name => globalStats[name].configured !== false && !globalStats[name].refreshing);
                refreshAllBtn.disabled = !ready.length;
                refreshAllBtn.addEventListener('click', () => doRefreshGlobal(ready));

                globalActions.appendChild(refreshAllBtn);
                globalSection.appendChild(globalActions);
            }

            wrapper.appendChild(globalSection);

            const userSection = document.createElement('div');
            userSection.className = 'cache-admin-section';
            const userTitle = document.createElement('h4');
            userTitle.className = 'cache-section-title';
            userTitle.textContent = 'User Caches';
            userSection.appendChild(userTitle);
            const userNote = document.createElement('p');
            userNote.className = 'setting-description';
            userNote.style.marginBottom = '12px';
            userNote.textContent = 'Plex accounts can have their own files. The Jellyfin and Emby files above are shared indexes for matching titles.';
            userSection.appendChild(userNote);

            const users = data.users || [];
            const knownServices = ['plex', 'jellyfin', 'emby'];
            const usersWithCache = users.filter(u =>
                knownServices.some(s => u.stats[s] && u.stats[s].cache_exists)
            );

            if (usersWithCache.length === 0) {
                const empty = document.createElement('p');
                empty.className = 'setting-description';
                empty.textContent = 'No user-specific caches found.';
                userSection.appendChild(empty);
            } else {
                const grid = document.createElement('div');
                grid.className = 'cache-service-grid';
                for (const user of usersWithCache) {
                    grid.appendChild(createUserCacheCard(user, knownServices));
                }
                userSection.appendChild(grid);
            }

            wrapper.appendChild(userSection);
            if (services.some(name => globalStats[name].refreshing)) {
                setTimeout(() => { if (wrapper.isConnected && !document.hidden) loadCacheData(); }, 5000);
            }
        }

        function createGlobalServiceCard(service, stats) {
            const card = document.createElement('div');
            card.className = 'cache-service-card';

            const title = document.createElement('div');
            title.className = 'cache-card-name';
            title.textContent = {plex: 'Plex', emby: 'Emby', jellyfin: 'Jellyfin'}[service];
            card.appendChild(title);
            function metric(name, value) {
                const row = document.createElement('div');
                row.className = 'cache-stat-row';
                const key = document.createElement('span');
                key.className = 'cache-stat-label';
                key.textContent = name;
                const text = document.createElement('span');
                text.textContent = value ?? '—';
                row.append(key, text);
                card.appendChild(row);
            }
            metric('Cache', stats.refreshing ? 'Updating…' : stats.configured === false ? 'Offline' :
                stats.cache_exists ? 'Ready' : 'Not built');
            metric('All movies', stats.all_count);
            metric('Unwatched', stats.unwatched_count);
            metric('Last file update', stats.updated_at ? new Date(stats.updated_at * 1000).toLocaleString(
                undefined, {day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit'}) : '—');
            if (service !== 'plex') metric('Refresh', 'All movies only');

            const actions = document.createElement('div');
            actions.className = 'user-actions';

            const refreshTitle = (service !== 'plex')
                ? 'Refresh (rebuilds All Movies cache only)'
                : 'Refresh';
            const refreshBtn = document.createElement('button');
            refreshBtn.className = 'user-action';
            refreshBtn.title = refreshTitle;
            refreshBtn.innerHTML = '<i class="fa-solid fa-rotate"></i>';
            refreshBtn.setAttribute('aria-label', 'Refresh ' + title.textContent + ' cache');
            refreshBtn.disabled = stats.configured === false || stats.refreshing;
            refreshBtn.addEventListener('click', () => doRefreshGlobal([service]));
            actions.appendChild(refreshBtn);

            card.appendChild(actions);
            return card;
        }

        function createUserCacheCard(user, knownServices) {
            const card = document.createElement('div');
            card.className = 'cache-service-card';

            const activeServices = knownServices.filter(s => user.stats[s] && user.stats[s].cache_exists);
            const iconsHtml = activeServices.map(s =>
                `<img src="/static/logos/${s}.svg" class="cache-service-icon" title="${s}" alt="${s}">`
            ).join('');

            let statsHtml = '';
            for (const s of activeServices) {
                const st = user.stats[s];
                if (s === 'plex') {
                    statsHtml += `<div class="cache-stat-row"><span class="cache-stat-label">Unwatched:</span><span>${st.unwatched_count}</span></div>`;
                    statsHtml += `<div class="cache-stat-row"><span class="cache-stat-label">All Movies:</span><span>${st.all_count}</span></div>`;
                } else {
                    statsHtml += `<div class="cache-stat-row"><span class="cache-stat-label">All Movies:</span><span>${st.all_count}</span></div>`;
                }
            }

            card.innerHTML = `
                <div class="cache-card-name">
                    <span>${user.display_username}</span>
                    <span class="cache-service-icons">${iconsHtml}</span>
                </div>
                ${statsHtml}
            `;

            const actions = document.createElement('div');
            actions.className = 'user-actions';

            const refreshBtn = document.createElement('button');
            refreshBtn.className = 'user-action';
            refreshBtn.title = 'Refresh';
            refreshBtn.innerHTML = '<i class="fa-solid fa-rotate"></i>';
            refreshBtn.addEventListener('click', () => doRefreshUserCache(user.internal_username));
            actions.appendChild(refreshBtn);

            card.appendChild(actions);
            return card;
        }

        async function doRefreshGlobal(services) {
            for (const control of wrapper.querySelectorAll('button')) control.disabled = true;
            const results = await Promise.allSettled(services.map(async service => {
                const response = await fetch('/api/refresh_global_cache', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrfToken() },
                    body: JSON.stringify({ service })
                });
                const data = await response.json().catch(() => null);
                if (!response.ok || !data?.success) throw new Error(data?.message || 'Refresh unavailable');
            }));
            const failed = services.filter((_, i) => results[i].status === 'rejected');
            const started = services.length - failed.length;
            if (failed.length) {
                const prefix = started ? started + (started === 1 ? ' refresh started. ' : ' refreshes started. ') : '';
                showError(prefix + 'Could not start a refresh for ' + failed.join(', ') + '. Check the server and try again.');
            } else {
                showSuccess(services.length === 1 ? 'Cache refresh started' : 'Cache refreshes started');
            }
            setTimeout(() => { if (wrapper.isConnected) loadCacheData(); }, 1200);
        }

        async function doRefreshUserCache(username) {
            try {
                const resp = await fetch(`/api/user_cache/build/${username}`, {
                    method: 'POST',
                    headers: { 'X-CSRFToken': getCsrfToken() }
                });
                if (!resp.ok) {
                    const d = await resp.json();
                    throw new Error(d.message || `Failed to refresh cache for ${username}`);
                }
                showSuccess(`Cache refresh started for ${username}!`);
                setTimeout(loadCacheData, 1000);
            } catch (err) {
                showError(err.message);
            }
        }

        loadCacheData();
        container.appendChild(wrapper);
    }

    initialize();
});
