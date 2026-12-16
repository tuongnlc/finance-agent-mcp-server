document.addEventListener('DOMContentLoaded', () => {
    const fullHost = `https://${window.location.hostname}/mcp`;
    // Update all elements with class "app-host"
    document.querySelectorAll('.app-host').forEach(el => {
        el.textContent = fullHost;
    });

    const pyCode = document.querySelector('pre code.language-python');
    if (pyCode) {
        pyCode.textContent = pyCode.textContent.replace('databricks-app-url', fullHost);
    }

    hljs.highlightAll();

    loadTools();
});

function escapeHtml(value) {
    return String(value)
        .replaceAll('&', '&amp;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;')
        .replaceAll("'", '&#39;');
}

async function loadTools() {
    const container = document.getElementById('tools-list');
    if (!container) return;

    try {
        const res = await fetch('/tools');
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const tools = await res.json();

        if (!Array.isArray(tools) || tools.length === 0) {
            container.innerHTML = '<div class="text-gray-400">No tools registered.</div>';
            return;
        }

        container.innerHTML = tools.map(tool => {
            const properties = (tool.input_schema && tool.input_schema.properties) || {};
            const params = Object.keys(properties);
            const paramBadges = params.length
                ? params.map(p => `<span class="bg-gray-900 text-gray-300 text-xs px-2 py-1 rounded font-mono">${escapeHtml(p)}</span>`).join(' ')
                : '<span class="text-gray-500 text-xs">no parameters</span>';

            return `
                <div class="bg-gray-800 shadow sm:rounded-lg p-5">
                    <h3 class="text-lg font-medium text-white font-mono">${escapeHtml(tool.name)}</h3>
                    <p class="mt-2 text-sm text-gray-300 whitespace-pre-line">${escapeHtml(tool.description)}</p>
                    <div class="mt-3 flex flex-wrap gap-2 items-center">
                        <span class="text-xs text-gray-500">params:</span>
                        ${paramBadges}
                    </div>
                </div>`;
        }).join('');
    } catch (err) {
        container.innerHTML = `<div class="text-red-400">Failed to load tools: ${escapeHtml(err)}</div>`;
    }
}

