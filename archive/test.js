
const API = '';

function toast(msg, type = 'info') {
    const el = document.createElement('div');
    el.className = 'toast ' + type;
    el.textContent = msg;
    document.getElementById('toast-container').appendChild(el);
    setTimeout(() => el.remove(), 4000);
}

let allBrands = {};

async function loadBrands() {
    try {
        const res = await fetch(API + '/api/brands');
        if (res.status === 401) {
            toast('Session expired. Please log in.', 'error');
            setTimeout(() => window.location.href = '/login', 2000);
            return;
        }
        allBrands = await res.json();
        const sel = document.getElementById('brandSelector');
        sel.replaceChildren();
        sel.insertAdjacentHTML('beforeend', Object.entries(allBrands).map(([id, cfg]) => 
            `<option value="${esc(id)}">${esc(cfg.brand_icon || '🧠')} ${esc(cfg.name)}</option>`
        ).join(''));
        applyBrandTheme();
    } catch (e) {
        console.error('Failed to load brands', e);
    }
}

function applyBrandTheme() {
    const sel = document.getElementById('brandSelector');
    if (!sel || !sel.value || !allBrands[sel.value]) return;
    
    const activeBrand = allBrands[sel.value];
    const themeColor = activeBrand.theme_color || '#6c63ff';
    const brandIcon = activeBrand.brand_icon || '🧠';
    
    // Update CSS variables
    document.documentElement.style.setProperty('--accent', themeColor);
    
    // Convert hex to rgb for glow
    let hex = themeColor.replace('#', '');
    if (hex.length === 3) hex = hex.split('').map(c => c+c).join('');
    if (hex.length === 6) {
        const r = parseInt(hex.substring(0,2), 16);
        const g = parseInt(hex.substring(2,4), 16);
        const b = parseInt(hex.substring(4,6), 16);
        document.documentElement.style.setProperty('--accent-glow', `rgba(${r}, ${g}, ${b}, 0.25)`);
    }
    
    // Update UI headers
    document.getElementById('brand-header-title').textContent = `${brandIcon} ${activeBrand.name} Agent`;
    document.getElementById('page-title').textContent = `${activeBrand.name} – Admin Dashboard`;
}


async function loadDrafts() {
    try {
        const brandId = document.getElementById('brandSelector').value;
        const res = await fetch(API + '/api/drafts?brand_id=' + brandId);
        const drafts = await res.json();
        renderDrafts(drafts);
        updateStats(drafts);
    } catch (e) {
        toast('Failed to load drafts: ' + e.message, 'error');
    }
}

function updateStats(drafts) {
    document.getElementById('stat-total').textContent = drafts.length;
    document.getElementById('stat-pending').textContent =
        drafts.filter(d => d.state === 'pending_review').length;
    document.getElementById('stat-approved').textContent =
        drafts.filter(d => d.state === 'approved').length;
    document.getElementById('stat-published').textContent =
        drafts.filter(d => d.state === 'published').length;
}

function renderDrafts(drafts) {
    const container = document.getElementById('drafts-container');
    if (!drafts.length) {
        container.replaceChildren();
        container.insertAdjacentHTML('beforeend', `
            <div class="empty-state">
                <div class="icon">📭</div>
                <p>No drafts yet. Hit <strong>Run Full Pipeline</strong> to start.</p>
            </div>`);
        return;
    }
    container.replaceChildren();
    container.insertAdjacentHTML('beforeend', drafts.map(d => `
        <div class="draft-card ${d.state === 'pending_review' ? 'pending' : d.state}">
            <div class="draft-header">
                <div class="draft-title">${esc(d.theme_title)}</div>
                <div style="display: flex; gap: 0.4rem; align-items: center;">
                    ${d.social_appeal_score !== undefined && d.social_appeal_score !== null ? `
                        <span class="score-badge ${d.social_appeal_score >= 0.8 ? 'high' : d.social_appeal_score >= 0.5 ? 'medium' : 'low'}">
                            Appeal: ${Math.round(d.social_appeal_score * 100)}%
                        </span>
                    ` : ''}
                    <span class="state-badge ${d.state === 'pending_review' ? 'pending' : d.state}">
                        ${d.state.replace('_', ' ')}
                    </span>
                </div>
            </div>
            
            ${d.cover_image_url ? `
            <div class="cover-image-section" style="margin-bottom: 0.75rem; border-radius: 8px; overflow: hidden; max-height: 220px; border: 1px solid rgba(255,255,255,0.08);">
                <img src="${esc(d.cover_image_url)}" alt="Post Cover Image" style="width: 100%; height: auto; max-height: 220px; object-fit: cover;" />
            </div>
            ` : ''}

            <div class="draft-summary">${esc(d.summary_short)}</div>
            
            ${d.short_video_script && d.short_video_script.length > 0 ? `
            <div class="video-studio-container">
                <div class="smartphone-frame">
                    <div class="smartphone-notch"></div>
                    ${d.generated_video_url ? `
                        <video src="${esc(d.generated_video_url)}" autoplay loop muted playsinline style="position: absolute; top: 0; left: 0; width: 100%; height: 100%; object-fit: cover; z-index: 1;"></video>
                    ` : `
                        <div class="video-bg" style="background-image: url('${esc(d.cover_image_url || 'https://images.unsplash.com/photo-1620712943543-bcc4688e7485?auto=format&fit=crop&w=800&q=80')}');"></div>
                        <div class="video-overlay">
                            <div class="video-text-container">
                                ${d.short_video_script.map(line => `
                                    <div class="video-script-line">${esc(line)}</div>
                                `).join('')}
                            </div>
                        </div>
                    `}
                    <div class="video-ui-side" style="z-index: 2;">
                        <div class="video-icon">❤️</div>
                        <div class="video-icon">💬</div>
                        <div class="video-icon">↗️</div>
                    </div>
                </div>
                ${!d.generated_video_url && d.state === 'pending_review' ? `
                    <div style="margin-top: 1rem;">
                        <button class="btn-secondary" onclick="generateVideo('${d.draft_id}')" id="btn-video-${d.draft_id}" style="width: 100%; border: 1px solid var(--accent); color: var(--accent);">
                            ✨ Generate Video with Fal.ai
                        </button>
                    </div>
                ` : ''}
            </div>
            ` : ''}

            ${d.flashcard_question && d.flashcard_answer ? `
            <div class="flashcard-container">
                <div class="flashcard">
                    <div class="flashcard-face flashcard-front">
                        <div class="flashcard-label">🧠 AI Flashcard</div>
                        <div class="flashcard-text">${esc(d.flashcard_question)}</div>
                        <div style="font-size: 0.7rem; margin-top: 0.5rem; opacity: 0.6;">(Hover to reveal)</div>
                    </div>
                    <div class="flashcard-face flashcard-back">
                        <div class="flashcard-label">Answer</div>
                        <div class="flashcard-text">${esc(d.flashcard_answer)}</div>
                    </div>
                </div>
            </div>
            ` : ''}

            <div class="draft-tags">
                ${(d.theme_tags || []).map(t => `<span class="tag">${esc(t)}</span>`).join('')}
            </div>
            <div class="copy-section">
                <div class="copy-label">Media Override (Image/Video URL)</div>
                ${d.state === 'pending_review' ? `
                    <input type="url" class="copy-textarea" style="height: 40px; padding: 0.5rem;" id="media-override-${d.draft_id}" placeholder="Enter an image or video URL to override the default..." value="${esc(d.cover_image_url || '')}">
                ` : `
                    <div class="copy-block">${esc(d.cover_image_url || 'No media')}</div>
                `}
            </div>
            <div class="copy-section">
                <div class="copy-label">Discord Copy</div>
                ${d.state === 'pending_review' ? `
                    <textarea class="copy-textarea" id="discord-copy-${d.draft_id}">${esc(d.discord_copy)}</textarea>
                ` : `
                    <div class="copy-block">${esc(d.discord_copy)}</div>
                `}
            </div>
            <div class="copy-section">
                <div class="copy-label">LinkedIn Copy (Nutshell)</div>
                ${d.state === 'pending_review' ? `
                    <textarea class="copy-textarea" id="linkedin-copy-${d.draft_id}">${esc(d.linkedin_copy)}</textarea>
                ` : `
                    <div class="copy-block">${esc(d.linkedin_copy)}</div>
                `}
            </div>
            <div class="copy-section">
                <div class="copy-label">Blog Post Copy</div>
                ${d.state === 'pending_review' ? `
                    <textarea class="copy-textarea" id="blog-copy-${d.draft_id}">${esc(d.blog_copy || '')}</textarea>
                ` : `
                    <div class="copy-block">${esc(d.blog_copy || '')}</div>
                `}
            </div>
            
            ${d.state === 'pending_review' ? `
            <div class="refinement-section" style="margin-top: 1rem; border-top: 1px solid rgba(255,255,255,0.06); padding-top: 1rem;">
                <div class="copy-label" style="color: var(--accent); font-weight: 600;">✨ Interactive Copy Refinement</div>
                <div style="display: flex; gap: 0.4rem; margin-top: 0.5rem; flex-wrap: wrap; margin-bottom: 0.5rem;">
                    <button class="btn-secondary" onclick="setRefinePrompt('${d.draft_id}', 'Make it punchier and add more hype and excitement for LinkedIn!')" style="font-size: 0.7rem; padding: 0.3rem 0.6rem;">🔥 More Hype</button>
                    <button class="btn-secondary" onclick="setRefinePrompt('${d.draft_id}', 'Summarize it much shorter into just 2-3 bullet points.')" style="font-size: 0.7rem; padding: 0.3rem 0.6rem;">✂️ Keep it Brief</button>
                    <button class="btn-secondary" onclick="setRefinePrompt('${d.draft_id}', 'Make it highly technical and focus heavily on the GitHub repository and architecture.')" style="font-size: 0.7rem; padding: 0.3rem 0.6rem;">💻 More Technical</button>
                    <button class="btn-secondary" onclick="setRefinePrompt('${d.draft_id}', 'Add more emotion and storytelling. Make it feel personal and relatable.')" style="font-size: 0.7rem; padding: 0.3rem 0.6rem;">❤️ More Emotion</button>
                </div>
                <div style="display: flex; gap: 0.5rem;">
                    <input type="text" id="refine-input-${d.draft_id}" placeholder="e.g. make it brief, add more hype, be more Casually Technical..." style="flex: 1; padding: 0.5rem 0.8rem; background: var(--bg); border: 1px solid rgba(255,255,255,0.1); border-radius: 8px; color: var(--text); font-family: var(--font); font-size: 0.82rem;" onkeydown="if(event.key==='Enter') refineDraft('${d.draft_id}')" />
                    <button class="btn-primary" onclick="refineDraft('${d.draft_id}')" style="padding: 0.5rem 1rem; border-radius: 8px; font-size: 0.78rem;" id="btn-refine-${d.draft_id}">Refine Copy</button>
                </div>
            </div>
            ` : ''}

            ${d.appeal_feedback ? `
            <div class="feedback-section">
                <div class="feedback-label">💡 Curation Feedback & Suggestions</div>
                <div class="feedback-block">${esc(d.appeal_feedback)}</div>
            </div>
            ` : ''}
            ${d.state === 'pending_review' ? `
            <div class="draft-actions">
                <button class="btn-approve" onclick="approveReject('${d.draft_id}', true)">✅ Approve & Publish</button>
                <button class="btn-reject" onclick="approveReject('${d.draft_id}', false)">❌ Reject</button>
            </div>` : ''}
        </div>
    `).join('');
}

function esc(s) {
    if (!s) return '';
    const d = document.createElement('div');
    d.textContent = s;
    return d.innerHTML;
}

async function approveReject(draftId, approved) {
    if (!approved) {
        try {
            const res = await fetch(API + '/api/drafts/' + draftId + '/reject', { method: 'POST' });
            if (!res.ok) throw new Error(await res.text());
            toast('Draft rejected and logged for Pioneer Adaptive Inference feedback.', 'info');
            loadDrafts();
        } catch (e) {
            toast('Action failed: ' + e.message, 'error');
        }
        return;
    }

    const action = {
        draft_id: draftId,
        approver_username: 'admin',
        approved: true,
    };
    const discordEl = document.getElementById(`discord-copy-${draftId}`);
    const linkedinEl = document.getElementById(`linkedin-copy-${draftId}`);
    const blogEl = document.getElementById(`blog-copy-${draftId}`);
    if (discordEl) action.edited_discord_copy = discordEl.value;
    if (linkedinEl) action.edited_linkedin_copy = linkedinEl.value;
    if (blogEl) action.edited_blog_copy = blogEl.value;
    
    const mediaEl = document.getElementById(`media-override-${draftId}`);
    if (mediaEl && mediaEl.value) action.edited_cover_image_url = mediaEl.value;

    try {
        const res = await fetch(API + '/api/drafts/' + draftId + '/action', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(action),
        });
        const data = await res.json();
        
        if (data.publish_result) {
            const ch = data.publish_result.channels || {};
            const failed = Object.entries(ch)
                .filter(([_, r]) => !r.success)
                .map(([name, r]) => `${name} (${r.error || 'unknown error'})`);
            const succeeded = Object.entries(ch)
                .filter(([_, r]) => r.success)
                .map(([name, _]) => name);
                
            let msg = '';
            if (succeeded.length > 0) {
                msg += `✅ Published to: ${succeeded.join(', ')}. `;
            }
            if (failed.length > 0) {
                msg += `❌ Failed: ${failed.join(', ')}.`;
                toast(msg, 'error');
            } else {
                toast(msg, 'success');
            }
        } else {
            toast('Approved ' + (data.new_state || ''), approved ? 'success' : 'info');
        }
        loadDrafts();
    } catch (e) {
        toast('Action failed: ' + e.message, 'error');
    }
}

function setRefinePrompt(draftId, text) {
    const inputEl = document.getElementById(`refine-input-${draftId}`);
    if (inputEl) {
        inputEl.value = text;
        refineDraft(draftId);
    }
}

async function refineDraft(draftId) {
    const inputEl = document.getElementById(`refine-input-${draftId}`);
    const btnEl = document.getElementById(`btn-refine-${draftId}`);
    const instruction = inputEl.value.trim();
    if (!instruction) {
        toast('Please enter a refinement prompt!', 'info');
        return;
    }

    const discordCopy = document.getElementById(`discord-copy-${draftId}`)?.value || '';
    const linkedinCopy = document.getElementById(`linkedin-copy-${draftId}`)?.value || '';
    const blogCopy = document.getElementById(`blog-copy-${draftId}`)?.value || '';

    btnEl.innerHTML = '<span class="spinner" style="margin-right: 0; width: 12px; height: 12px;"></span>';
    btnEl.disabled = true;

    try {
        const payload = {
            instruction: instruction,
            discord_copy: discordCopy,
            linkedin_copy: linkedinCopy,
            blog_copy: blogCopy
        };

        const res = await fetch(API + `/api/drafts/${draftId}/refine`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload),
        });
        if (!res.ok) {
            throw new Error(await res.text());
        }
        toast('Draft copies refined successfully!', 'success');
        loadDrafts();
    } catch (e) {
        toast('Refinement failed: ' + e.message, 'error');
    } finally {
        btnEl.textContent = 'Refine Copy';
        btnEl.disabled = false;
    }
}

async function generateVideo(draftId) {
    const btnEl = document.getElementById('btn-video-' + draftId);
    if (!btnEl) return;
    
    btnEl.innerHTML = '<span class="spinner"></span> Generating Video... (Takes 30-60s)';
    btnEl.disabled = true;

    try {
        const res = await fetch(API + `/api/drafts/${draftId}/generate-video`, { method: 'POST' });
        if (res.status === 401) {
            toast('Session expired', 'error');
            setTimeout(() => window.location.href = '/login', 2000);
            return;
        }
        if (!res.ok) {
            throw new Error(await res.text());
        }
        toast('Video generated successfully!', 'success');
        loadDrafts(); // reload to show the new video UI
    } catch (e) {
        toast('Video generation failed: ' + e.message, 'error');
        btnEl.innerHTML = '✨ Generate Video with Fal.ai';
        btnEl.disabled = false;
    }
}

async function runPipeline() {
    const brandId = document.getElementById('brandSelector').value;
    const btn = document.getElementById('btn-pipeline');
    btn.innerHTML = '<span class="spinner"></span> <span id="pipeline-status">Initializing...</span>';
    btn.disabled = true;
    
    const statuses = [
        "Crawling RSS feeds...",
        "Scraping active URLs...",
        "Filtering low-relevance content...",
        "Clustering topics...",
        "Curating drafts with Gemini...",
        "Running quality checks...",
        "Finalizing media..."
    ];
    let statusIndex = 0;
    const progressInterval = setInterval(() => {
        const el = document.getElementById('pipeline-status');
        if(el && statusIndex < statuses.length) {
            el.innerText = statuses[statusIndex];
            statusIndex++;
        }
    }, 4000);

    try {
        const res = await fetch(API + '/api/pipeline/run?brand_id=' + brandId, { method: 'POST' });
        if (res.status === 401) {
            clearInterval(progressInterval);
            toast('Session expired', 'error');
            setTimeout(() => window.location.href = '/login', 2000);
            return;
        }
        const data = await res.json();
        clearInterval(progressInterval);
        toast(`Pipeline done: ${data.articles_crawled} articles → ${data.drafts_created} drafts`, 'success');
        loadDrafts();
    } catch (e) {
        clearInterval(progressInterval);
        toast('Pipeline failed: ' + e.message, 'error');
    } finally {
        clearInterval(progressInterval);
        btn.innerHTML = '⚡ Run Full Pipeline';
        btn.disabled = false;
    }
}

async function triggerCrawl() {
    const brandId = document.getElementById('brandSelector').value;
    try {
        toast('Crawling feeds…', 'info');
        const res = await fetch(API + '/api/crawl?brand_id=' + brandId, { method: 'POST' });
        const articles = await res.json();
        toast(`Crawl complete: ${articles.length} relevant articles found.`, 'success');
    } catch (e) {
        toast('Crawl failed: ' + e.message, 'error');
    }
}

// Initial load
loadBrands().then(() => loadDrafts());

// --- Brand Settings UI ---
let currentBrandsConfig = {};

async function openBrandSettings() {
    const brandId = document.getElementById('brandSelector').value;
    try {
        if (!brandId) { toast('Please select or create a brand first', 'error'); return; }
        const res = await fetch(API + '/api/brands');
        if (res.status === 401) {
            toast('Session expired. Please log in again.', 'error');
            setTimeout(() => window.location.href = '/login', 2000);
            return;
        }
        if (!res.ok) throw new Error('Failed to load brands');
        currentBrandsConfig = await res.json();
        const brand = currentBrandsConfig[brandId];
        if (!brand) { toast('Brand config missing', 'error'); return; }
        
        document.getElementById('edit-brand-name').value = brand.name || '';
        document.getElementById('edit-brand-theme-color').value = brand.theme_color || '#6c63ff';
        document.getElementById('edit-brand-icon').value = brand.brand_icon || '🧠';
        document.getElementById('edit-brand-prompt').value = brand.system_prompt || '';
        document.getElementById('edit-brand-seo').value = (brand.seo_pillars || []).join(', ');
        
        const env = brand.env_overrides || {};
        document.getElementById('edit-api-gemini').value = env.GEMINI_API_KEY || '';
        document.getElementById('edit-api-fal').value = env.FAL_KEY || '';
        document.getElementById('edit-api-twitter').value = env.TWITTER_API_KEY || '';
        document.getElementById('edit-api-mastodon').value = env.MASTODON_ACCESS_TOKEN || '';
        document.getElementById('edit-api-discord').value = env.DISCORD_WEBHOOK_URL || '';
        document.getElementById('edit-api-linkedin').value = env.LINKEDIN_ACCESS_TOKEN || '';
        
        currentFeeds = [...(brand.custom_feeds || [])];
        renderFeeds();
        
        document.getElementById('brand-modal').style.display = 'flex';
    } catch (e) {
        toast('Failed to load brand config: ' + e.message, 'error');
    }
}

function closeBrandSettings() {
    document.getElementById('brand-modal').style.display = 'none';
}

async function saveBrandSettings() {
    const brandId = document.getElementById('brandSelector').value;
    const payload = {
        name: document.getElementById('edit-brand-name').value.trim(),
        theme_color: document.getElementById('edit-brand-theme-color').value,
        brand_icon: document.getElementById('edit-brand-icon').value.trim(),
        system_prompt: document.getElementById('edit-brand-prompt').value.trim(),
        seo_pillars: document.getElementById('edit-brand-seo').value.split(',').map(s=>s.trim()).filter(Boolean),
        custom_feeds: currentFeeds,
        env_overrides: {
            GEMINI_API_KEY: document.getElementById('edit-api-gemini').value.trim(),
            FAL_KEY: document.getElementById('edit-api-fal').value.trim(),
            TWITTER_API_KEY: document.getElementById('edit-api-twitter').value.trim(),
            MASTODON_ACCESS_TOKEN: document.getElementById('edit-api-mastodon').value.trim(),
            DISCORD_WEBHOOK_URL: document.getElementById('edit-api-discord').value.trim(),
            LINKEDIN_ACCESS_TOKEN: document.getElementById('edit-api-linkedin').value.trim()
        }
    };
    
    // Clean up empty API keys to fallback to env vars
    for (const k in payload.env_overrides) {
        if (!payload.env_overrides[k]) delete payload.env_overrides[k];
    }
    
    try {
        const res = await fetch(API + '/api/brands/' + brandId, {
            method: 'PUT',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(payload)
        });
        if (!res.ok) throw new Error('Failed to update');
        toast('Brand settings saved successfully!', 'success');
        closeBrandSettings();
        loadBrands();
    } catch (e) {
        toast('Failed to save settings: ' + e.message, 'error');
    }
}

let currentFeeds = [];

function renderFeeds() {
    const container = document.getElementById('edit-brand-feeds-container');
    container.innerHTML = '';
    currentFeeds.forEach((feed, idx) => {
        let label = "Unknown";
        let url = "";
        if (typeof feed === "string") {
            url = feed;
            label = "Legacy Feed";
        } else {
            label = feed.label || "Custom Feed";
            url = feed.url || "";
        }
        const div = document.createElement('div');
        div.style.display = 'flex';
        div.style.gap = '0.5rem';
        div.style.alignItems = 'center';
        div.innerHTML = `
            <input type="text" value="${label}" disabled style="flex: 1; padding: 0.4rem;">
            <input type="text" value="${url}" disabled style="flex: 2; padding: 0.4rem;">
            <button class="btn-danger" style="padding: 0.4rem 0.6rem;" onclick="removeFeedSource(${idx})">🗑️</button>
        `;
        container.appendChild(div);
    });
}

function addFeedSource() {
    const label = document.getElementById('new-feed-label').value.trim();
    const url = document.getElementById('new-feed-url').value.trim();
    if (!label || !url) {
        toast('Label and URL are required', 'error');
        return;
    }
    currentFeeds.push({ label, url, origin: 'Custom' });
    document.getElementById('new-feed-label').value = '';
    document.getElementById('new-feed-url').value = '';
    renderFeeds();
}

function removeFeedSource(idx) {
    currentFeeds.splice(idx, 1);
    renderFeeds();
}

function openNewBrandModal() {
    document.getElementById('new-brand-id').value = '';
    document.getElementById('new-brand-name').value = '';
    document.getElementById('new-brand-theme-color').value = '#6c63ff';
    document.getElementById('new-brand-icon').value = '🧠';
    document.getElementById('new-brand-prompt').value = 'You are the AI Curative Editor for this brand.';
    document.getElementById('new-brand-modal').style.display = 'flex';
}

function closeNewBrandModal() {
    document.getElementById('new-brand-modal').style.display = 'none';
}

async function createBrand() {
    const payload = {
        id: document.getElementById('new-brand-id').value.trim(),
        name: document.getElementById('new-brand-name').value.trim(),
        theme_color: document.getElementById('new-brand-theme-color').value,
        brand_icon: document.getElementById('new-brand-icon').value.trim(),
        system_prompt: document.getElementById('new-brand-prompt').value.trim()
    };
    
    try {
        const res = await fetch(API + '/api/brands', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(payload)
        });
        if (!res.ok) {
            const errData = await res.json();
            throw new Error(errData.detail || 'Failed to create brand');
        }
        toast('Brand created successfully!', 'success');
        closeNewBrandModal();
        await loadBrands();
        document.getElementById('brandSelector').value = payload.id;
        loadDrafts();
    } catch (e) {
        toast('Failed to create brand: ' + e.message, 'error');
    }
}
