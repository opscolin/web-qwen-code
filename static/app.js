// API Base URL
const API_BASE = '/api';

// State
let currentSessionId = null;
let sessions = [];
let isLoading = false;

// Simple code block formatting (highlight.js is optional)
function formatCodeBlock(str, lang) {
    const escaped = str.replace(/&/g, '&amp;')
                       .replace(/</g, '&lt;')
                       .replace(/>/g, '&gt;')
                       .replace(/"/g, '&quot;')
                       .replace(/'/g, '&#039;');
    
    if (lang) {
        return `<pre class="code-block"><code class="hljs language-${lang}">${escaped}</code></pre>`;
    }
    return `<pre class="code-block"><code class="hljs">${escaped}</code></pre>`;
}

// Markdown parser (using markdown-it)
const md = window.markdownit({
    html: true,
    linkify: true,
    typographer: true,
    highlight: function(str, lang) {
        return formatCodeBlock(str, lang);
    }
});

// DOM Elements
const sessionsList = document.getElementById('sessionsList');
const chatMessages = document.getElementById('chatMessages');
const chatTitle = document.getElementById('chatTitle');
const chatForm = document.getElementById('chatForm');
const messageInput = document.getElementById('messageInput');
const sendBtn = document.getElementById('sendBtn');
const newChatBtn = document.getElementById('newChatBtn');
const deleteSessionBtn = document.getElementById('deleteSessionBtn');
const editModal = document.getElementById('editModal');
const editTitleInput = document.getElementById('editTitleInput');
const cancelEditBtn = document.getElementById('cancelEditBtn');
const saveEditBtn = document.getElementById('saveEditBtn');
const modeBadge = document.getElementById('modeBadge');

// Load current mode
async function loadMode() {
    try {
        const response = await fetch(`${API_BASE}/mode`);
        const data = await response.json();
        if (modeBadge) {
            modeBadge.textContent = data.mode.toUpperCase();
            modeBadge.className = `mode-badge ${data.mode}`;
        }
    } catch (error) {
        console.error('Failed to load mode:', error);
    }
}

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    loadMode();
    loadSessions();
    setupEventListeners();
});

// Event Listeners
function setupEventListeners() {
    newChatBtn.addEventListener('click', createNewSession);
    chatForm.addEventListener('submit', handleSubmit);
    deleteSessionBtn.addEventListener('click', deleteCurrentSession);
    
    // Modal events
    cancelEditBtn.addEventListener('click', closeModal);
    saveEditBtn.addEventListener('click', saveTitleEdit);
    editModal.addEventListener('click', (e) => {
        if (e.target === editModal) closeModal();
    });
    
    // Auto-resize textarea
    messageInput.addEventListener('input', function() {
        this.style.height = 'auto';
        this.style.height = Math.min(this.scrollHeight, 150) + 'px';
    });
    
    // Enter to send (Shift+Enter for new line)
    messageInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            if (!sendBtn.disabled) handleSubmit(e);
        }
    });
}

// Load all sessions
async function loadSessions() {
    try {
        const response = await fetch(`${API_BASE}/sessions`);
        sessions = await response.json();
        renderSessionsList();
    } catch (error) {
        console.error('Failed to load sessions:', error);
    }
}

// Render sessions list
function renderSessionsList() {
    if (sessions.length === 0) {
        sessionsList.innerHTML = '<p style="color: var(--text-secondary); text-align: center; padding: 20px;">No chats yet</p>';
        return;
    }

    sessionsList.innerHTML = sessions.map(session => `
        <div class="session-item ${session.session_id === currentSessionId ? 'active' : ''}"
             data-session-id="${session.session_id}">
            <div class="session-title" title="${escapeHtml(session.title)}">${escapeHtml(session.title)}</div>
            <div class="session-meta">${session.message_count} msgs</div>
            <div class="session-actions">
                <button class="edit-btn" title="Rename" onclick="openEditModal('${session.session_id}', '${escapeHtml(session.title)}')">✏️</button>
            </div>
        </div>
    `).join('');

    // Add click handlers
    sessionsList.querySelectorAll('.session-item').forEach(item => {
        item.addEventListener('click', (e) => {
            if (!e.target.classList.contains('edit-btn')) {
                selectSession(item.dataset.sessionId);
            }
        });
    });
}

// Select a session
async function selectSession(sessionId) {
    if (sessionId === currentSessionId) return;
    
    // Clear current session first
    currentSessionId = null;
    chatMessages.innerHTML = '<div class="loading-spinner">Loading...</div>';
    
    // Update UI to show selecting state
    renderSessionsList();
    
    try {
        const response = await fetch(`${API_BASE}/sessions/${sessionId}`);
        const session = await response.json();

        currentSessionId = sessionId;
        chatTitle.textContent = session.title;
        deleteSessionBtn.style.display = 'block';
        messageInput.disabled = false;
        sendBtn.disabled = false;

        // Re-render sessions list to update active state
        renderSessionsList();
        
        // Render messages
        renderMessages(session.messages);
    } catch (error) {
        console.error('Failed to load session:', error);
        chatMessages.innerHTML = '<div class="error-message">Failed to load session</div>';
    }
}

// Render messages
function renderMessages(messages) {
    if (!messages || messages.length === 0) {
        chatMessages.innerHTML = `
            <div class="welcome-message">
                <h3>Start a conversation! 💬</h3>
                <p>Type a message below to begin chatting with Qwen.</p>
            </div>
        `;
        return;
    }
    
    // Render each message with proper HTML
    chatMessages.innerHTML = messages.map(msg => createMessageHTML(msg.role, msg.content, msg.timestamp)).join('');
    
    // Scroll to bottom
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

// Create message HTML with Markdown rendering
function createMessageHTML(role, content, timestamp) {
    const renderedContent = md.render(content);
    const timeStr = timestamp ? formatTime(timestamp) : new Date().toLocaleTimeString();
    
    // Store raw markdown in data attribute for copying
    const escapedContent = escapeHtml(content);
    
    return `
        <div class="message message-${role}">
            <div class="message-avatar">${role === 'user' ? '👤' : '🤖'}</div>
            <div class="message-content">
                <div class="message-content-rendered" data-raw-markdown="${escapedContent}">${renderedContent}</div>
                <div class="message-actions">
                    <span class="message-time">${timeStr}</span>
                    <div class="message-copy-btns">
                        <button class="btn-copy" onclick="copyMessage(this, 'markdown')" title="Copy Markdown">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                                <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                            </svg>
                            MD
                        </button>
                        <button class="btn-copy" onclick="copyMessage(this, 'html')" title="Copy HTML">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <polyline points="16 18 22 12 16 6"></polyline>
                                <polyline points="8 6 2 12 8 18"></polyline>
                            </svg>
                            HTML
                        </button>
                    </div>
                </div>
            </div>
        </div>
    `;
}

// Copy message content
function copyMessage(btn, format) {
    const messageEl = btn.closest('.message');
    const contentRendered = messageEl.querySelector('.message-content-rendered');
    
    let textToCopy;
    
    if (format === 'html') {
        textToCopy = contentRendered.innerHTML;
    } else {
        // For Markdown, get the raw markdown from data attribute
        const rawMarkdown = contentRendered.getAttribute('data-raw-markdown');
        if (rawMarkdown) {
            // Unescape HTML entities to get original markdown
            const textarea = document.createElement('textarea');
            textarea.innerHTML = rawMarkdown;
            textToCopy = textarea.value;
        } else {
            textToCopy = contentRendered.textContent || '';
        }
    }
    
    navigator.clipboard.writeText(textToCopy).then(() => {
        // Show feedback
        const originalText = btn.innerHTML;
        btn.innerHTML = '✓ Copied!';
        btn.classList.add('copied');
        setTimeout(() => {
            btn.innerHTML = originalText;
            btn.classList.remove('copied');
        }, 2000);
    }).catch(err => {
        console.error('Failed to copy:', err);
        alert('Failed to copy to clipboard');
    });
}

// Create new session
async function createNewSession() {
    try {
        const response = await fetch(`${API_BASE}/sessions`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ title: null })
        });
        
        const data = await response.json();
        await loadSessions();
        await selectSession(data.session_id);
        messageInput.focus();
    } catch (error) {
        console.error('Failed to create session:', error);
    }
}

// Handle form submit - with streaming support
async function handleSubmit(e) {
    e.preventDefault();

    const message = messageInput.value.trim();
    if (!message || !currentSessionId || isLoading) return;

    // Store message for streaming handler
    messageInput.dataset.lastMessage = message;

    // Clear input
    messageInput.value = '';
    messageInput.style.height = 'auto';

    // Set loading state
    setLoading(true);

    // Remove welcome message if exists
    const welcomeMsg = chatMessages.querySelector('.welcome-message');
    if (welcomeMsg) welcomeMsg.remove();

    // Add user message to UI immediately
    appendMessage('user', message);

    // Show typing indicator below user message
    showTypingIndicator();

    // Create assistant message element for streaming
    const assistantMessageEl = createAssistantMessageElement();

    try {
        // Use streaming fetch
        await streamResponse(assistantMessageEl, message);
    } catch (error) {
        console.error('Streaming failed, trying non-streaming mode:', error);
        
        // Fallback to non-streaming mode
        try {
            await nonStreamingResponse(assistantMessageEl, message);
        } catch (fallbackError) {
            console.error('Non-streaming also failed:', fallbackError);
            removeTypingIndicator();
            appendMessage('assistant', '❌ Sorry, an error occurred. Please try again.');
        }
    } finally {
        setLoading(false);
    }
}

// Stream response from server
async function streamResponse(messageEl, message) {
    const messageContentEl = messageEl.querySelector('.message-content-text');
    const rawContentParts = [];  // Store raw markdown chunks

    try {
        const response = await fetch(`${API_BASE}/sessions/${currentSessionId}/chat?stream=true`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message })
        });

        console.log('Response status:', response.status, 'Content-Type:', response.headers.get('content-type'));

        if (!response.ok) {
            const errorText = await response.text();
            console.error('API error response:', errorText);
            throw new Error(`API request failed: ${response.status} ${response.statusText}`);
        }

        if (!response.body) {
            throw new Error('ReadableStream not supported in this browser');
        }

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';

        while (true) {
            const { done, value } = await reader.read();
            if (done) break;

            buffer += decoder.decode(value, { stream: true });
            const lines = buffer.split('\n');
            buffer = lines.pop() || ''; // Keep incomplete line in buffer

            for (const line of lines) {
                if (line.startsWith('data: ')) {
                    try {
                        const data = JSON.parse(line.slice(6));

                        if (data.error) {
                            console.error('Stream error:', data.error);
                            throw new Error(data.error);
                        }

                        if (data.chunk) {
                            messageContentEl.textContent += data.chunk;
                            rawContentParts.push(data.chunk);  // Store raw markdown
                            // Scroll to bottom
                            chatMessages.scrollTop = chatMessages.scrollHeight;
                        }

                        if (data.done) {
                            removeTypingIndicator();
                            // Combine raw markdown
                            const rawContent = rawContentParts.join('');

                            // Render Markdown
                            const renderedHTML = md.render(rawContent);
                            messageContentEl.innerHTML = renderedHTML;

                            // Store raw markdown in data attribute
                            messageContentEl.setAttribute('data-raw-markdown', escapeHtml(rawContent));

                            messageContentEl.classList.remove('message-content-text');
                            messageContentEl.classList.add('message-content-rendered');

                            // Add actions bar
                            const actionsEl = document.createElement('div');
                        actionsEl.className = 'message-actions';
                        actionsEl.innerHTML = `
                            <span class="message-time">${new Date().toLocaleTimeString()}</span>
                            <div class="message-copy-btns">
                                <button class="btn-copy" onclick="copyMessage(this, 'markdown')" title="Copy Markdown">
                                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                                    </svg>
                                    MD
                                </button>
                                <button class="btn-copy" onclick="copyMessage(this, 'html')" title="Copy HTML">
                                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                        <polyline points="16 18 22 12 16 6"></polyline>
                                        <polyline points="8 6 2 12 8 18"></polyline>
                                    </svg>
                                    HTML
                                </button>
                            </div>
                        `;
                        messageEl.querySelector('.message-content').appendChild(actionsEl);

                        // Refresh sessions list
                        await loadSessions();
                        break;
                    }
                } catch (parseError) {
                    console.error('Failed to parse stream data:', parseError, 'Line:', line);
                }
            }
        }
        }
    } catch (error) {
        console.error('Stream response error:', error);
        removeTypingIndicator();
        throw error;
    }
}

// Create assistant message element
function createAssistantMessageElement() {
    const messageEl = document.createElement('div');
    messageEl.className = 'message message-assistant';
    messageEl.innerHTML = `
        <div class="message-avatar">🤖</div>
        <div class="message-content">
            <div class="message-content-text"></div>
        </div>
    `;
    chatMessages.appendChild(messageEl);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return messageEl;
}

// Non-streaming response fallback
async function nonStreamingResponse(messageEl, message) {
    try {
        const response = await fetch(`${API_BASE}/sessions/${currentSessionId}/chat?stream=false`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ message })
        });

        if (!response.ok) {
            throw new Error(`API request failed: ${response.status}`);
        }

        const data = await response.json();
        const responseText = data.response;

        removeTypingIndicator();

        // Render the response
        const messageContentEl = messageEl.querySelector('.message-content-text');
        messageContentEl.innerHTML = md.render(responseText);
        messageContentEl.classList.remove('message-content-text');
        messageContentEl.classList.add('message-content-rendered');
        messageContentEl.setAttribute('data-raw-markdown', escapeHtml(responseText));

        // Add actions bar
        const actionsEl = document.createElement('div');
        actionsEl.className = 'message-actions';
        actionsEl.innerHTML = `
            <span class="message-time">${new Date().toLocaleTimeString()}</span>
            <div class="message-copy-btns">
                <button class="btn-copy" onclick="copyMessage(this, 'markdown')" title="Copy Markdown">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                        <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                    </svg>
                    MD
                </button>
                <button class="btn-copy" onclick="copyMessage(this, 'html')" title="Copy HTML">
                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                        <polyline points="16 18 22 12 16 6"></polyline>
                        <polyline points="8 6 2 12 8 18"></polyline>
                    </svg>
                    HTML
                </button>
            </div>
        `;
        messageEl.querySelector('.message-content').appendChild(actionsEl);

        // Refresh sessions list
        await loadSessions();

    } catch (error) {
        throw error;
    }
}

// Append a message to the chat (for user messages)
function appendMessage(role, content) {
    const welcomeMsg = chatMessages.querySelector('.welcome-message');
    if (welcomeMsg) welcomeMsg.remove();

    const messageEl = document.createElement('div');
    messageEl.className = `message message-${role}`;
    
    if (role === 'user') {
        // User messages don't need Markdown rendering
        messageEl.innerHTML = `
            <div class="message-avatar">👤</div>
            <div class="message-content">
                <div class="message-content-rendered">${escapeHtml(content)}</div>
                <div class="message-actions">
                    <span class="message-time">${new Date().toLocaleTimeString()}</span>
                </div>
            </div>
        `;
    } else {
        // Assistant messages use Markdown
        const renderedContent = md.render(content);
        messageEl.innerHTML = `
            <div class="message-avatar">🤖</div>
            <div class="message-content">
                <div class="message-content-rendered">${renderedContent}</div>
                <div class="message-actions">
                    <span class="message-time">${new Date().toLocaleTimeString()}</span>
                    <div class="message-copy-btns">
                        <button class="btn-copy" onclick="copyMessage(this, 'markdown')" title="Copy Markdown">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect>
                                <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path>
                            </svg>
                            MD
                        </button>
                        <button class="btn-copy" onclick="copyMessage(this, 'html')" title="Copy HTML">
                            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <polyline points="16 18 22 12 16 6"></polyline>
                                <polyline points="8 6 2 12 8 18"></polyline>
                            </svg>
                            HTML
                        </button>
                    </div>
                </div>
            </div>
        `;
    }

    chatMessages.appendChild(messageEl);
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

// Show typing indicator
function showTypingIndicator() {
    const indicator = document.createElement('div');
    indicator.className = 'message message-assistant typing-indicator-container';
    indicator.id = 'typingIndicator';
    indicator.innerHTML = `
        <div class="message-avatar">🤖</div>
        <div class="message-content">
            <div class="typing-indicator">
                <span></span>
                <span></span>
                <span></span>
            </div>
        </div>
    `;
    chatMessages.appendChild(indicator);
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

// Remove typing indicator
function removeTypingIndicator() {
    const indicator = document.getElementById('typingIndicator');
    if (indicator) indicator.remove();
}

// Delete current session
async function deleteCurrentSession() {
    if (!currentSessionId) return;
    
    if (!confirm('Are you sure you want to delete this chat?')) return;
    
    try {
        await fetch(`${API_BASE}/sessions/${currentSessionId}`, {
            method: 'DELETE'
        });
        
        currentSessionId = null;
        chatTitle.textContent = 'Select a chat';
        deleteSessionBtn.style.display = 'none';
        messageInput.disabled = true;
        sendBtn.disabled = true;
        chatMessages.innerHTML = `
            <div class="welcome-message">
                <h3>Welcome to Qwen Chat! 👋</h3>
                <p>Create a new chat or select an existing one to start conversation.</p>
            </div>
        `;
        
        await loadSessions();
    } catch (error) {
        console.error('Failed to delete session:', error);
    }
}

// Open edit modal
function openEditModal(sessionId, currentTitle) {
    editTitleInput.value = currentTitle;
    editModal.dataset.sessionId = sessionId;
    editModal.classList.add('show');
    editTitleInput.focus();
}

// Close modal
function closeModal() {
    editModal.classList.remove('show');
}

// Save title edit
async function saveTitleEdit() {
    const sessionId = editModal.dataset.sessionId;
    const newTitle = editTitleInput.value.trim();
    
    if (!newTitle) return;
    
    try {
        await fetch(`${API_BASE}/sessions/${sessionId}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ title: newTitle })
        });
        
        await loadSessions();
        
        if (sessionId === currentSessionId) {
            chatTitle.textContent = newTitle;
        }
        
        closeModal();
    } catch (error) {
        console.error('Failed to update title:', error);
    }
}

// Set loading state
function setLoading(loading) {
    isLoading = loading;
    sendBtn.disabled = loading;
    messageInput.disabled = loading;
    
    if (loading) {
        // Typing indicator is shown separately
    } else {
        messageInput.focus();
    }
}

// Escape HTML
function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

// Format timestamp
function formatTime(timestamp) {
    if (!timestamp) return '';
    const date = new Date(timestamp);
    return date.toLocaleString();
}
