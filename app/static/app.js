/**
 * 自媒体智能助手 - 前端交互逻辑
 */

// ============================================
// 全局状态
// ============================================
const state = {
    currentMode: 'hotspot',
    messages: [],
    isLoading: false,
    uploadedImage: null,
    uploadedFile: null,
    referenceAnalysis: '',
    referenceTopic: '',
    lastImagePrompts: [],
    lastQualityResult: null,
    lastQualityInput: ''
};

// 模式配置
const modeConfig = {
    hotspot: {
        title: '热点追踪',
        icon: 'fa-fire',
        placeholder: '询问今日热点，或输入领域获取个性化建议...',
        hints: ['今日热点有哪些？', '科技领域热点', '娱乐八卦热点', '帮我分析追哪个热点'],
        api: '/api/hotspot/suggest',
        method: 'GET'
    },
    content: {
        title: '内容生成',
        icon: 'fa-pen-fancy',
        placeholder: '输入选题关键词，如「AI 取代打工人」...',
        hints: ['生成脚本', '生成文案', '生成配图', '生成封面图'],
        api: '/api/content/generate',
        method: 'POST'
    },
    video: {
        title: '爆款拆解',
        icon: 'fa-video',
        placeholder: '粘贴视频或图文链接，我来拆解爆款逻辑...',
        hints: ['分析这个视频链接', '分析这篇图文链接', '拆解爆款结构', '提取文案技巧'],
        api: '/api/video/analyze',
        method: 'POST'
    },
    analysis: {
        title: '数据分析',
        icon: 'fa-chart-line',
        placeholder: '输入文案脚本，或上传图片进行质量检测...',
        hints: ['分析账号数据', '诊断内容问题', '优化建议', '上传数据图片'],
        api: '/api/analysis/url',
        method: 'POST'
    },
    quality: {
        title: '质量检测',
        icon: 'fa-magnifying-glass-chart',
        placeholder: '输入文案脚本，或上传封面图/图片进行质量检测...',
        hints: ['检测这段口播脚本质量', '分析这个标题好不好', '上传封面图检测', '给我改进建议'],
        api: '/api/quality/check',
        method: 'POST'
    }
};

// ============================================
// DOM 元素
// ============================================
const elements = {
    chatMessages: document.getElementById('chatMessages'),
    userInput: document.getElementById('userInput'),
    sendBtn: document.getElementById('sendBtn'),
    pageTitle: document.getElementById('pageTitle'),
    inputHints: document.getElementById('inputHints'),
    inputOptions: document.getElementById('inputOptions'),
    loadingOverlay: document.getElementById('loadingOverlay'),
    navItems: document.querySelectorAll('.nav-item'),
    quickBtns: document.querySelectorAll('.quick-btn'),
    clearChat: document.getElementById('clearChat'),
    exportChat: document.getElementById('exportChat'),
    imageModal: document.getElementById('imageModal'),
    uploadArea: document.getElementById('uploadArea'),
    imageInput: document.getElementById('imageInput'),
    previewArea: document.getElementById('previewArea'),
    imagePreview: document.getElementById('imagePreview'),
    closeModal: document.getElementById('closeModal'),
    cancelUpload: document.getElementById('cancelUpload'),
    confirmUpload: document.getElementById('confirmUpload')
};

// ============================================
// 初始化
// ============================================
document.addEventListener('DOMContentLoaded', () => {
    initEventListeners();
    updateUIForMode('hotspot');
    loadChatHistory();
});

function initEventListeners() {
    // 导航切换
    elements.navItems.forEach(item => {
        item.addEventListener('click', () => {
            const mode = item.dataset.mode;
            switchMode(mode);
        });
    });

    // 快捷按钮
    elements.quickBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            const action = btn.dataset.action;
            switchMode(action);
        });
    });

    // 发送消息
    elements.sendBtn.addEventListener('click', sendMessage);
    elements.userInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendMessage();
        }
    });

    // 自动调整输入框高度
    elements.userInput.addEventListener('input', autoResizeTextarea);

    // 清空对话
    elements.clearChat.addEventListener('click', clearChat);

    // 导出对话
    elements.exportChat.addEventListener('click', exportChat);

    // 图片上传模态框
    elements.uploadArea.addEventListener('click', () => elements.imageInput.click());
    elements.uploadArea.addEventListener('dragover', handleDragOver);
    elements.uploadArea.addEventListener('drop', handleDrop);
    elements.imageInput.addEventListener('change', handleImageSelect);
    elements.closeModal.addEventListener('click', closeImageModal);
    elements.cancelUpload.addEventListener('click', closeImageModal);
    elements.confirmUpload.addEventListener('click', confirmImageUpload);

    // 对话区内的动态按钮事件（爆款拆解 -> 内容生成）
    elements.chatMessages.addEventListener('click', (e) => {
        const goContentBtn = e.target.closest('.go-content-btn');
        if (goContentBtn) {
            handleGoContentFromViral();
            return;
        }
        const rewriteBtn = e.target.closest('.rewrite-quality-btn');
        if (rewriteBtn) {
            handleQualityRewrite();
        }
    });
}

function handleGoContentFromViral() {
    if (!state.referenceAnalysis) {
        addMessage('assistant', '当前没有可用的爆款拆解上下文，请先完成一次爆款拆解。', 'error');
        return;
    }
    switchMode('content');
    if (state.referenceTopic) {
        elements.userInput.value = state.referenceTopic;
    }
    elements.userInput.focus();
    autoResizeTextarea();
    addMessage(
        'assistant',
        '已切换到 **内容生成**，并自动带入爆款拆解原因。你可以直接发送，或先修改选题关键词。'
    );
}

// ============================================
// 模式切换
// ============================================
function switchMode(mode) {
    if (!modeConfig[mode]) return;
    
    state.currentMode = mode;
    
    // 更新导航状态
    elements.navItems.forEach(item => {
        item.classList.toggle('active', item.dataset.mode === mode);
    });
    
    // 更新 UI
    updateUIForMode(mode);
    
    // 添加系统消息
    const config = modeConfig[mode];
    addMessage('assistant', `已切换到 **${config.title}** 模式。${config.placeholder}`);
}

function updateUIForMode(mode) {
    const config = modeConfig[mode];
    
    // 更新标题
    elements.pageTitle.innerHTML = `
        <i class="fas ${config.icon}"></i>
        ${config.title}
    `;
    
    // 更新占位符
    elements.userInput.placeholder = config.placeholder;
    
    // 更新提示标签
    elements.inputHints.innerHTML = config.hints.map(hint => 
        `<span class="hint-tag" data-hint="${hint}">${hint}</span>`
    ).join('');
    
    // 绑定提示标签点击事件
    elements.inputHints.querySelectorAll('.hint-tag').forEach(tag => {
        tag.addEventListener('click', () => {
            elements.userInput.value = tag.dataset.hint;
            elements.userInput.focus();
        });
    });
    
    // 更新输入选项（根据模式显示不同选项）
    updateInputOptions(mode);
}

function updateInputOptions(mode) {
    let optionsHTML = '';
    
    switch(mode) {
        case 'analysis':
            optionsHTML = `
                <button class="hint-tag" id="uploadImageBtn">
                    <i class="fas fa-image"></i> 上传图片
                </button>
            `;
            break;
        case 'quality':
            optionsHTML = `
                <button class="hint-tag" id="uploadQualityImageBtn">
                    <i class="fas fa-image"></i> 上传封面图/图片
                </button>
            `;
            break;
        case 'content':
            optionsHTML = `
                <select class="hint-tag" id="platformSelect">
                    <option value="weibo">微博</option>
                    <option value="zhihu">知乎</option>
                    <option value="douyin">抖音</option>
                    <option value="xiaohongshu">小红书</option>
                    <option value="bilibili">B站</option>
                </select>
                <select class="hint-tag" id="contentTypeSelect">
                    <option value="post">短帖</option>
                    <option value="thread">长文</option>
                    <option value="script">口播脚本</option>
                    <option value="note">图文笔记</option>
                </select>
            `;
            break;
        case 'hotspot':
            optionsHTML = `
                <select class="filter-select" id="hotspotPlatform">
                    <option value="">全部平台</option>
                    <option value="weibo">微博</option>
                    <option value="zhihu">知乎</option>
                    <option value="douyin">抖音</option>
                    <option value="bilibili">B站</option>
                    <option value="baidu">百度</option>
                </select>
                <select class="filter-select" id="hotspotTrack">
                    <option value="">全部赛道</option>
                    <option value="科技数码">科技数码</option>
                    <option value="美食探店">美食探店</option>
                    <option value="情感">情感</option>
                    <option value="知识教程">知识教程</option>
                    <option value="娱乐搞笑">娱乐搞笑</option>
                    <option value="生活日常">生活日常</option>
                    <option value="健身运动">健身运动</option>
                    <option value="财经投资">财经投资</option>
                    <option value="母婴育儿">母婴育儿</option>
                    <option value="游戏">游戏</option>
                    <option value="旅行">旅行</option>
                    <option value="时尚穿搭">时尚穿搭</option>
                    <option value="宠物">宠物</option>
                </select>
            `;
            break;
    }
    
    elements.inputOptions.innerHTML = optionsHTML;
    
    // 绑定上传图片按钮
    if (mode === 'analysis') {
        document.getElementById('uploadImageBtn').addEventListener('click', openImageModal);
    }
    if (mode === 'quality') {
        const btn = document.getElementById('uploadQualityImageBtn');
        if (btn) btn.addEventListener('click', openImageModal);
    }
}

// ============================================
// 消息处理
// ============================================
async function sendMessage() {
    const text = elements.userInput.value.trim();
    if (!text || state.isLoading) return;
    if (state.currentMode === 'quality') {
        state.lastQualityInput = text;
    }
    
    // 添加用户消息
    addMessage('user', text);
    elements.userInput.value = '';
    autoResizeTextarea();
    
    // 显示加载状态
    showLoading();
    
    try {
        // 调用 API
        const response = await callAPI(text);
        
        // 添加助手回复
        if (response) {
            // 图文笔记：直接自动生成配图，不再先输出文案+按钮
            if (state.currentMode === 'content' && isNoteAutoImageMode()) {
                await handleNoteAutoImages(response);
            } else {
                addMessage('assistant', formatResponse(response));
            }
        }
    } catch (error) {
        console.error('API 调用失败:', error);
        addMessage('assistant', `请求失败：${error.message || '未知错误'}`, 'error');
    } finally {
        hideLoading();
        saveChatHistory();
    }
}

function addMessage(role, content, type = 'normal') {
    const message = {
        role,
        content,
        type,
        timestamp: new Date().toISOString()
    };
    
    state.messages.push(message);
    
    // 隐藏欢迎界面
    const welcomeScreen = document.getElementById('welcomeScreen');
    if (welcomeScreen) {
        welcomeScreen.style.display = 'none';
    }
    
    // 创建消息元素
    const messageEl = document.createElement('div');
    messageEl.className = `message ${role}`;
    
    const time = new Date().toLocaleTimeString('zh-CN', { 
        hour: '2-digit', 
        minute: '2-digit' 
    });
    
    const avatarIcon = role === 'assistant' ? 'fa-robot' : 'fa-user';
    const contentHTML = type === 'error' 
        ? `<div class="error-message"><i class="fas fa-exclamation-circle"></i> ${content}</div>`
        : renderMarkdown(content);
    
    messageEl.innerHTML = `
        <div class="message-avatar">
            <i class="fas ${avatarIcon}"></i>
        </div>
        <div class="message-content-wrapper">
            <div class="message-content">${contentHTML}</div>
            <div class="message-time">${time}</div>
        </div>
    `;
    
    elements.chatMessages.appendChild(messageEl);
    scrollToBottom();
    
    // 绑定生成图片按钮事件
    const generateBtn = messageEl.querySelector('#generateImagesBtn');
    if (generateBtn) {
        generateBtn.addEventListener('click', handleGenerateImages);
    }
}

function isNoteAutoImageMode() {
    const contentType = document.getElementById('contentTypeSelect');
    return (contentType && contentType.value === 'note');
}

async function handleNoteAutoImages(contentResp) {
    const prompts = (contentResp && contentResp.image_prompts) ? contentResp.image_prompts : [];
    if (!Array.isArray(prompts) || prompts.length === 0) {
        // 没有配图描述就退回常规展示
        addMessage('assistant', formatContentResponse(contentResp));
        return;
    }

    // 存储配图描述供后续复用
    state.lastImagePrompts = prompts;

    // 直接生成图片（不额外插入“生成配图”的用户消息）
    try {
        const resp = await fetch('/api/content/generate-images', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ prompts, size: '1024x1024' })
        });

        if (!resp.ok) {
            const rawText = await resp.text().catch(() => '');
            let detail = rawText;
            try {
                const j = JSON.parse(rawText || '{}');
                detail =
                    j.error ||
                    (typeof j.detail === 'string' ? j.detail : (j.detail ? JSON.stringify(j.detail) : '')) ||
                    rawText;
            } catch (e) {
                // ignore
            }
            throw new Error(detail || `HTTP ${resp.status}`);
        }

        const data = await resp.json().catch(() => ({}));
        if (data.images && data.images.length > 0) {
            let html = '### 已为你生成图文配图\n\n';
            (data.images || []).forEach((img, i) => {
                if (img.success && img.url) {
                    html += `**图片 ${i + 1}**\n`;
                    html += `![配图${i + 1}](${img.url})\n\n`;
                    html += `![图片链接](${img.url})\n\n`;
                } else {
                    html += `**图片 ${i + 1}** 生成失败：${img.error}\n\n`;
                }
            });
            addMessage('assistant', html);
        } else {
            const err = data && data.error ? String(data.error) : '图片生成失败，请检查是否配置了 OPENAI_API_KEY/IMAGE_API_KEY。';
            addMessage('assistant', err, 'error');
        }
    } catch (e) {
        addMessage('assistant', `图片生成失败：${e.message || '未知错误'}`, 'error');
    }
}

async function handleGenerateImages() {
    if (!state.lastImagePrompts || state.lastImagePrompts.length === 0) {
        addMessage('assistant', '没有可用的配图描述，请先生成内容。', 'error');
        return;
    }
    
    addMessage('user', '生成配图');
    showLoading();
    
    try {
        const response = await fetch('/api/content/generate-images', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                prompts: state.lastImagePrompts,
                size: '1024x1024'
            })
        });
        
        if (!response.ok) {
            // 兼容后端返回非 JSON（例如 500 时的纯文本/HTML）
            const rawText = await response.text().catch(() => '');
            let detail = rawText;
            try {
                const j = JSON.parse(rawText || '{}');
                detail =
                    j.error ||
                    (typeof j.detail === 'string' ? j.detail : (j.detail ? JSON.stringify(j.detail) : '')) ||
                    rawText;
            } catch (e) {
                // ignore
            }
            throw new Error(detail || `HTTP ${response.status}`);
        }
        
        const data = await response.json().catch(() => ({}));
        
        if (data.images && data.images.length > 0) {
            let html = '### 生成的配图\n\n';
            data.images.forEach((img, i) => {
                if (img.success && img.url) {
                    html += `**图片 ${i + 1}**\n`;
                    html += `![配图${i + 1}](${img.url})\n\n`;
                    html += `![图片链接](${img.url})\n\n`;
                } else {
                    html += `**图片 ${i + 1}** 生成失败：${img.error}\n\n`;
                }
            });
            addMessage('assistant', html);
        } else {
            const err = data && data.error ? String(data.error) : '图片生成失败，请检查是否配置了 OPENAI_API_KEY/IMAGE_API_KEY。';
            addMessage('assistant', err, 'error');
        }
    } catch (error) {
        console.error('图片生成失败:', error);
        addMessage('assistant', `图片生成失败：${error.message}`, 'error');
    } finally {
        hideLoading();
        saveChatHistory();
    }
}

function renderMarkdown(text) {
    // 简单的 Markdown 渲染
    return text
        // 代码块
        .replace(/```(\w+)?\n([\s\S]*?)```/g, '<pre><code>$2</code></pre>')
        // 行内代码
        .replace(/`([^`]+)`/g, '<code>$1</code>')
        // 图片（必须在链接之前处理）
        .replace(/!\[([^\]]*)\]\(([^)]+)\)/g, '<img src="$2" alt="$1" style="max-width:100%;border-radius:8px;margin:8px 0;">')
        // 链接
        .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank">$1</a>')
        // 粗体
        .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
        // 斜体
        .replace(/\*([^*]+)\*/g, '<em>$1</em>')
        // 换行
        .replace(/\n/g, '<br>');
}

function formatResponse(response) {
    // 根据不同模式格式化响应
    const mode = state.currentMode;
    
    if (typeof response === 'string') {
        return response;
    }
    
    switch(mode) {
        case 'hotspot':
            return formatHotspotResponse(response);
        case 'content':
            return formatContentResponse(response);
        case 'video':
            return formatVideoResponse(response);
        case 'analysis':
            return formatAnalysisResponse(response);
        case 'quality':
            return formatQualityResponse(response);
        default:
            return JSON.stringify(response, null, 2);
    }
}

function formatHotspotResponse(data) {
    // 后端返回字段为 hot_lists，不是 hotspots
    const hotLists = data.hot_lists || data.hotspots;
    if (!hotLists || !Array.isArray(hotLists)) {
        return data.suggestions || '暂无热点数据';
    }
    
    let html = '### 今日热点榜单\n\n';
    hotLists.forEach((platformBlock) => {
        const name = platformBlock.platform_name || platformBlock.platform || '平台';
        html += `**${name}**\n`;
        (platformBlock.items || []).slice(0, 5).forEach((item, index) => {
            html += `${index + 1}. ${item.title}${item.hot_value ? `（热度：${item.hot_value}）` : ''}\n`;
        });
        html += '\n';
    });
    
    if (data.suggestions) {
        html += '\n### 追热点建议\n' + data.suggestions;
    }
    
    return html;
}

function formatContentResponse(data) {
    let html = '';
    const ct = document.getElementById('contentTypeSelect')?.value || '';
    
    if (data.title) {
        html += `### ${data.title}\n\n`;
    }
    
    if (data.copy) {
        html += `${data.copy}\n\n`;
    }
    
    if (data.hashtags && data.hashtags.length > 0) {
        html += `**推荐标签：** ${data.hashtags.map(t => `#${t}`).join(' ')}\n\n`;
    }
    
    if (data.image_prompts && data.image_prompts.length > 0) {
        html += '**配图描述：**\n';
        data.image_prompts.forEach((prompt, i) => {
            html += `${i + 1}. ${prompt}\n`;
        });
        html += '\n';
        // 存储配图描述供后续生成图片使用
        state.lastImagePrompts = data.image_prompts;
        // 图文笔记模式：发送时会自动生成图片，这里不再展示“生成配图”按钮
        if (ct !== 'note') {
            html += `<button class="go-content-btn" id="generateImagesBtn" style="margin-top:12px;"><i class="fas fa-image"></i> 生成配图</button>`;
        }
    }
    
    return html || '内容生成完成';
}

function formatVideoResponse(data) {
    let html = '';

    const info = data.source_info || data.video_info || {};
    const kind = data.source_kind || 'video';
    const kindText = kind === 'article' ? '图文' : '视频';

    if (Object.keys(info).length > 0) {
        html += `### ${kindText}信息\n\n`;
        html += `**标题：** ${info.title || '未知'}\n`;
        if (kind === 'video') {
            html += `**时长：** ${info.duration || '未知'}\n`;
            html += `**播放量：** ${info.view_count || '未知'}\n\n`;
        } else {
            html += `**作者：** ${info.author || '未知'}\n`;
            html += `**图片数：** ${info.image_count || 0}\n\n`;
        }
    }
    
    if (data.analysis) {
        html += `### 爆款分析\n\n${data.analysis}\n\n`;
    }
    
    if (data.key_points && data.key_points.length > 0) {
        html += `### 关键要点\n\n`;
        data.key_points.forEach((point, i) => {
            html += `${i + 1}. ${point}\n`;
        });
        html += '\n';
    }
    
    if (data.script_outline && data.script_outline.length > 0) {
        html += `### 脚本大纲\n\n`;
        data.script_outline.forEach((item, i) => {
            html += `${i + 1}. ${item}\n`;
        });
        html += '\n';
    }
    
    if (data.script) {
        html += `### 借鉴脚本\n\n${data.script}\n`;
    }

    // 保存“拆解 -> 生成”联动上下文
    const keyPointsText = Array.isArray(data.key_points) ? data.key_points.join('；') : '';
    state.referenceTopic = info.title || '';
    state.referenceAnalysis = [
        data.analysis ? `爆款分析：${data.analysis}` : '',
        keyPointsText ? `关键要点：${keyPointsText}` : '',
        data.script_outline ? `脚本大纲：${(data.script_outline || []).join('；')}` : '',
    ].filter(Boolean).join('\n\n');

    // 在结果末尾追加追问 + 一键跳转按钮
    html += `\n\n---\n\n需要我根据这个爆款拆解的原因来制订你的内容吗？\n\n<button class="go-content-btn">需要，去内容生成</button>\n`;
    
    if (data.error) {
        html += `\n\n**错误：** ${data.error}`;
    }
    
    return html || '爆款拆解完成';
}

function formatAnalysisResponse(data) {
    let html = '';
    
    if (data.platform) {
        html += `### 平台识别\n\n**${data.platform}**`;
        if (data.track) {
            html += ` · ${data.track}`;
        }
        html += '\n\n';
    }
    
    if (data.metric_report) {
        html += `### 数据诊断\n\n${data.metric_report}\n\n`;
    }
    
    if (data.suggestions) {
        html += `### 优化建议\n\n${data.suggestions}\n\n`;
    }
    
    if (data.score) {
        html += `**综合评分：** ${data.score}/100\n`;
    }
    
    if (data.error) {
        html += `\n\n**错误：** ${data.error}`;
    }
    
    return html || '数据分析完成';
}

function formatQualityResponse(data) {
    let html = '';
    state.lastQualityResult = data;
    
    if (typeof data.score === 'number') {
        html += `### 质量评分\n\n**${data.score}/100**\n\n`;
    }
    
    if (data.quality_report) {
        html += `### 综合判断\n\n${data.quality_report}\n\n`;
    }
    
    if (data.strengths && data.strengths.length > 0) {
        html += '### 优点\n\n';
        data.strengths.forEach((item, i) => {
            html += `${i + 1}. ${item}\n`;
        });
        html += '\n';
    }
    
    if (data.weaknesses && data.weaknesses.length > 0) {
        html += '### 不足\n\n';
        data.weaknesses.forEach((item, i) => {
            html += `${i + 1}. ${item}\n`;
        });
        html += '\n';
    }
    
    if (data.suggestions && data.suggestions.length > 0) {
        html += '### 改进建议\n\n';
        data.suggestions.forEach((item, i) => {
            html += `${i + 1}. ${item}\n`;
        });
        html += '\n';
    }
    
    if (data.error) {
        html += `\n\n**错误：** ${data.error}`;
    }
    
    if (!data.error && state.lastQualityInput) {
        html += '\n\n<button class="go-content-btn rewrite-quality-btn"><i class="fas fa-wand-magic-sparkles"></i> 一键改稿</button>';
    }
    
    return html || '质量检测完成';
}

async function handleQualityRewrite() {
    let originalText = state.lastQualityInput || '';
    let qualityReport = '';
    let strengths = [];
    let weaknesses = [];
    let suggestions = [];
    
    if (state.lastQualityResult) {
        qualityReport = state.lastQualityResult.quality_report || '';
        strengths = state.lastQualityResult.strengths || [];
        weaknesses = state.lastQualityResult.weaknesses || [];
        suggestions = state.lastQualityResult.suggestions || [];
    }
    
    if (!originalText) {
        const inputText = elements.userInput.value.trim();
        if (!inputText) {
            addMessage('assistant', '请输入需要改稿的文案，或先进行质量检测。', 'error');
            return;
        }
        originalText = inputText;
    }
    
    addMessage('user', '一键改稿');
    showLoading();
    
    try {
        const resp = await fetch('/api/quality/rewrite', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                original_text: originalText,
                quality_report: qualityReport,
                strengths: strengths,
                weaknesses: weaknesses,
                suggestions: suggestions,
                platform_hint: '',
                content_type_hint: ''
            })
        });
        
        if (!resp.ok) {
            const errorData = await resp.json().catch(() => ({}));
            const detail = errorData.detail
                ? (typeof errorData.detail === 'string' ? errorData.detail : JSON.stringify(errorData.detail))
                : JSON.stringify(errorData);
            throw new Error(`HTTP ${resp.status}: ${detail}`);
        }
        
        const data = await resp.json();
        if (data.error) {
            addMessage('assistant', `改稿失败：${data.error}`, 'error');
        } else {
            const content = `### 改稿结果\n\n${data.rewritten_text || '未返回改稿内容'}\n`;
            addMessage('assistant', content);
        }
    } catch (error) {
        addMessage('assistant', `改稿失败：${error.message || '未知错误'}`, 'error');
    } finally {
        hideLoading();
        saveChatHistory();
    }
}

// ============================================
// API 调用
// ============================================
async function callAPI(text) {
    const mode = state.currentMode;
    const config = modeConfig[mode];
    
    try {
        let response;
        
        switch(mode) {
            case 'hotspot':
                // 热点追踪使用 GET 请求
                const platformSelect = document.getElementById('hotspotPlatform');
                const trackSelect = document.getElementById('hotspotTrack');
                const params = new URLSearchParams();
                if (text) params.append('account_focus', text);
                if (platformSelect && platformSelect.value) {
                    params.append('platforms', platformSelect.value);
                }
                if (trackSelect && trackSelect.value) {
                    params.append('track', trackSelect.value);
                }
                response = await fetch(`${config.api}?${params.toString()}`, {
                    method: 'GET'
                });
                break;
                
            case 'content':
                // 内容生成使用 POST
                const platform = document.getElementById('platformSelect');
                const contentType = document.getElementById('contentTypeSelect');
                response = await fetch(config.api, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        topic: text,
                        platform: platform ? platform.value : 'weibo',
                        content_type: contentType ? contentType.value : 'post',
                        account_focus: '',
                        reference_analysis: state.referenceAnalysis || ''
                    })
                });
                break;
                
            case 'video':
                // 爆款拆解使用 POST，支持视频/图文链接
                if (!/^https?:\/\//i.test(text)) {
                    throw new Error('爆款拆解需要输入完整链接（以 http:// 或 https:// 开头）');
                }
                response = await fetch(config.api, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        source_url: text,
                        source_kind: 'auto',
                        target_platform: 'douyin',
                        account_focus: ''
                    })
                });
                break;
                
            case 'analysis':
                // 数据分析优先走上传接口（multipart）
                if (state.uploadedFile) {
                    const formData = new FormData();
                    formData.append('file', state.uploadedFile);
                    response = await fetch('/api/analysis/upload', {
                        method: 'POST',
                        body: formData
                    });
                } else if (/^https?:\/\//i.test(text)) {
                    response = await fetch(config.api, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            image_url: text,
                            platform_hint: '',
                            track_hint: ''
                        })
                    });
                } else {
                    throw new Error('请先上传图片');
                }
                break;

            case 'quality':
                // 质量检测支持：上传图片(+可选文案) / 图片 URL / 纯文本
                if (state.uploadedFile) {
                    const formData = new FormData();
                    formData.append('file', state.uploadedFile);
                    formData.append('text', text || '');
                    formData.append('content_type_hint', '');
                    response = await fetch('/api/quality/upload', {
                        method: 'POST',
                        body: formData
                    });
                } else if (/^https?:\/\//i.test(text)) {
                    response = await fetch(config.api, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            text: '',
                            image_url: text,
                            content_type_hint: ''
                        })
                    });
                } else {
                    response = await fetch(config.api, {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            text: text,
                            image_url: '',
                            content_type_hint: ''
                        })
                    });
                }
                break;
                
            default:
                response = await fetch(config.api, {
                    method: config.method || 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ query: text })
                });
        }
        
        if (!response.ok) {
            const errorData = await response.json().catch(() => ({}));
            console.error('API Error:', response.status, errorData);
            const detail = errorData.detail
                ? (typeof errorData.detail === 'string' ? errorData.detail : JSON.stringify(errorData.detail))
                : JSON.stringify(errorData);
            throw new Error(`HTTP ${response.status}: ${detail}`);
        }
        
        return await response.json();
    } catch (error) {
        console.error('API 调用失败:', error);
        throw error;
    }
}

function getMockResponse(mode, text) {
    // 模拟响应数据（用于测试）
    const mocks = {
        hotspot: {
            hotspots: [
                { title: 'AI 技术新突破引发热议', heat: '542万' },
                { title: '春节档电影票房创新高', heat: '423万' },
                { title: '新能源汽车市场格局变化', heat: '389万' },
                { title: '职场人心理健康引关注', heat: '356万' },
                { title: '年轻人消费观念转变', heat: '298万' }
            ],
            suggestions: '根据当前热点趋势，建议您关注 **AI 技术** 和 **职场话题**，这两个领域讨论度高且与您的账号定位契合。'
        },
        content: {
            title: 'AI 时代，打工人如何保持竞争力？',
            copy: '当 AI 开始接管重复性工作，我们的价值在哪里？\n\n最近看到很多朋友在担心被 AI 取代，但我想说的是：AI 是工具，不是对手。\n\n那些善于利用 AI 提升效率的人，才是真正掌握未来的人。\n\n与其焦虑，不如行动：\n1. 学会使用 AI 工具\n2. 培养创造力和判断力\n3. 专注于人际沟通和情感连接\n\n未来属于会驾驭 AI 的人，而不是被 AI 驾驭的人。',
            hashtags: ['AI', '职场成长', '个人提升', '未来趋势'],
            image_prompts: [
                '科技感办公室，人与机器人协作',
                '数据可视化图表展示效率提升',
                '职场人士自信微笑的肖像'
            ]
        },
        video: {
            analysis: '### 视频拆解分析\n\n**视频亮点：**\n1. 开头 3 秒抓住注意力 - 使用悬念式开场\n2. 节奏把控精准 - 每 15 秒设置一个信息点\n3. 配乐选择恰当 - 音乐与情绪起伏匹配\n\n**可学习技巧：**\n- 转场使用快速剪辑+音效\n- 字幕设计醒目且易读\n- 结尾有明确的 CTA（行动号召）\n\n**适用场景：** 知识类、教程类内容创作'
        },
        analysis: {
            report: '### 数据分析报告\n\n**账号整体表现：**\n- 近 7 天播放量增长 23%\n- 互动率维持在 4.5%，高于行业平均\n- 粉丝增长稳定，日均 +156\n\n**内容表现分析：**\n- 热点类内容表现最佳，平均播放 10w+\n- 教程类内容互动率高，评论区活跃\n- 生活类内容需要优化标题吸引力\n\n**优化建议：**\n1. 增加热点追踪频率\n2. 教程类内容可尝试系列化\n3. 发布时间建议调整至晚 8-10 点'
        }
    };
    
    return mocks[mode] || { message: '收到您的消息：' + text };
}

// ============================================
// 图片上传处理
// ============================================
function openImageModal() {
    elements.imageModal.classList.add('active');
}

function closeImageModal() {
    elements.imageModal.classList.remove('active');
    state.uploadedImage = null;
    state.uploadedFile = null;
    elements.imageInput.value = '';
    elements.previewArea.hidden = true;
    elements.uploadArea.style.display = 'block';
}

function handleDragOver(e) {
    e.preventDefault();
    e.stopPropagation();
}

function handleDrop(e) {
    e.preventDefault();
    e.stopPropagation();
    
    const files = e.dataTransfer.files;
    if (files.length > 0) {
        handleImageFile(files[0]);
    }
}

function handleImageSelect(e) {
    const file = e.target.files[0];
    if (file) {
        handleImageFile(file);
    }
}

function handleImageFile(file) {
    if (!file.type.startsWith('image/')) {
        alert('请选择图片文件');
        return;
    }
    
    const reader = new FileReader();
    reader.onload = (e) => {
        state.uploadedImage = e.target.result;
        state.uploadedFile = file;
        elements.imagePreview.src = e.target.result;
        elements.previewArea.hidden = false;
        elements.uploadArea.style.display = 'none';
    };
    reader.readAsDataURL(file);
}

async function confirmImageUpload() {
    const platform = document.getElementById('platformHint')?.value || '';
    const track = document.getElementById('trackHint')?.value || '';
    
    let message = state.currentMode === 'quality' ? '已上传封面图/图片' : '已上传图片';
    if (state.currentMode !== 'quality') {
        if (platform) message += `，平台：${platform}`;
        if (track) message += `，赛道：${track}`;
    }
    
    addMessage('user', message);
    
    // 先触发分析，再关闭模态框（关闭会清空 uploadedFile）
    showLoading();
    try {
        const response = await callAPI('');
        if (state.currentMode === 'quality') {
            addMessage('assistant', formatQualityResponse(response));
        } else {
            addMessage('assistant', formatAnalysisResponse(response));
        }
    } catch (error) {
        const prefix = state.currentMode === 'quality' ? '质量检测失败' : '数据分析失败';
        addMessage('assistant', `${prefix}：${error.message || '未知错误'}`, 'error');
    } finally {
        hideLoading();
        closeImageModal();
    }
}

// ============================================
// 工具函数
// ============================================
function autoResizeTextarea() {
    const textarea = elements.userInput;
    textarea.style.height = 'auto';
    textarea.style.height = Math.min(textarea.scrollHeight, 200) + 'px';
}

function scrollToBottom() {
    elements.chatMessages.scrollTop = elements.chatMessages.scrollHeight;
}

function showLoading() {
    state.isLoading = true;
    elements.loadingOverlay.classList.add('active');
    elements.sendBtn.disabled = true;
}

function hideLoading() {
    state.isLoading = false;
    elements.loadingOverlay.classList.remove('active');
    elements.sendBtn.disabled = false;
}

function clearChat() {
    if (confirm('确定要清空所有对话吗？')) {
        state.messages = [];
        elements.chatMessages.innerHTML = `
            <div class="welcome-screen" id="welcomeScreen">
                <div class="welcome-icon">
                    <i class="fas fa-robot"></i>
                </div>
                <h2>自媒体智能助手</h2>
                <p>选择左侧功能模块，开始你的创作之旅</p>
                <div class="quick-actions">
                    <button class="quick-btn" data-action="hotspot">
                        <i class="fas fa-fire"></i>
                        <span>今日热点</span>
                    </button>
                    <button class="quick-btn" data-action="content">
                        <i class="fas fa-pen-fancy"></i>
                        <span>生成文案</span>
                    </button>
                    <button class="quick-btn" data-action="video">
                        <i class="fas fa-video"></i>
                        <span>爆款拆解</span>
                    </button>
                    <button class="quick-btn" data-action="quality">
                        <i class="fas fa-magnifying-glass-chart"></i>
                        <span>质量检测</span>
                    </button>
                </div>
            </div>
        `;
        
        // 重新绑定快捷按钮事件
        elements.chatMessages.querySelectorAll('.quick-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                const action = btn.dataset.action;
                switchMode(action);
            });
        });
        
        localStorage.removeItem('chatHistory');
    }
}

function exportChat() {
    if (state.messages.length === 0) {
        alert('暂无对话内容可导出');
        return;
    }
    
    let content = '# 自媒体智能助手 - 对话记录\n\n';
    content += `导出时间：${new Date().toLocaleString('zh-CN')}\n\n`;
    content += '---\n\n';
    
    state.messages.forEach(msg => {
        const time = new Date(msg.timestamp).toLocaleString('zh-CN');
        const role = msg.role === 'user' ? '👤 用户' : '🤖 助手';
        content += `### ${role} · ${time}\n\n${msg.content}\n\n---\n\n`;
    });
    
    const blob = new Blob([content], { type: 'text/markdown' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `对话记录_${new Date().toISOString().slice(0, 10)}.md`;
    a.click();
    URL.revokeObjectURL(url);
}

function saveChatHistory() {
    localStorage.setItem('chatHistory', JSON.stringify(state.messages));
}

function loadChatHistory() {
    const history = localStorage.getItem('chatHistory');
    if (history) {
        try {
            const messages = JSON.parse(history);
            if (messages.length > 0) {
                document.getElementById('welcomeScreen').style.display = 'none';
                messages.forEach(msg => {
                    const messageEl = document.createElement('div');
                    messageEl.className = `message ${msg.role}`;
                    
                    const time = new Date(msg.timestamp).toLocaleTimeString('zh-CN', { 
                        hour: '2-digit', 
                        minute: '2-digit' 
                    });
                    
                    const avatarIcon = msg.role === 'assistant' ? 'fa-robot' : 'fa-user';
                    const contentHTML = msg.type === 'error' 
                        ? `<div class="error-message"><i class="fas fa-exclamation-circle"></i> ${msg.content}</div>`
                        : renderMarkdown(msg.content);
                    
                    messageEl.innerHTML = `
                        <div class="message-avatar">
                            <i class="fas ${avatarIcon}"></i>
                        </div>
                        <div class="message-content-wrapper">
                            <div class="message-content">${contentHTML}</div>
                            <div class="message-time">${time}</div>
                        </div>
                    `;
                    
                    elements.chatMessages.appendChild(messageEl);
                });
                state.messages = messages;
                scrollToBottom();
            }
        } catch (e) {
            console.error('加载历史记录失败:', e);
        }
    }
}

// ============================================
// 键盘快捷键
// ============================================
document.addEventListener('keydown', (e) => {
    // Ctrl/Cmd + K 清空输入
    if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
        e.preventDefault();
        elements.userInput.value = '';
        elements.userInput.focus();
    }
    
    // Ctrl/Cmd + Enter 发送
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
        e.preventDefault();
        sendMessage();
    }
    
    // ESC 关闭模态框
    if (e.key === 'Escape') {
        closeImageModal();
    }
});
