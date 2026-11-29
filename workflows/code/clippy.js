// Clippy: a small, dismissable mascot that nudges the next step in the RAG loop. Include-only
// (like boilerplate.js) - the pages build a short HTML message and wrap it with clippy(message).
// A wink at the lab's own "📎 Quellen" footer and at the late-90s Office assistant.
const clippy = (message) => `
<div class="clippy" role="note" aria-label="Lab assistant tip">
  <button class="clippy-x" aria-label="Dismiss" onclick="this.closest('.clippy').remove()">×</button>
  <svg class="clippy-pin" viewBox="0 0 48 84" aria-hidden="true">
    <g fill="none" stroke="#8a93a3" stroke-width="5" stroke-linecap="round" stroke-linejoin="round">
      <rect x="11" y="14" width="26" height="60" rx="13"/>
      <path d="M19 30 V58 a5 5 0 0 0 10 0 V24"/>
    </g>
    <g>
      <circle cx="18" cy="30" r="6" fill="#fff" stroke="#333" stroke-width="2"/>
      <circle cx="30" cy="30" r="6" fill="#fff" stroke="#333" stroke-width="2"/>
      <circle cx="19.5" cy="31.5" r="2.4" fill="#333"/>
      <circle cx="31.5" cy="31.5" r="2.4" fill="#333"/>
    </g>
  </svg>
  <div class="clippy-msg">${message}</div>
</div>
<style>
.clippy{position:fixed;right:18px;bottom:18px;max-width:320px;display:flex;gap:10px;align-items:flex-start;
  background:#fffbe6;border:1px solid #e3d79a;border-radius:12px;padding:12px 30px 12px 12px;
  box-shadow:0 8px 24px rgba(0,0,0,.16);font:14px/1.45 system-ui,sans-serif;color:#333;z-index:9999}
.clippy-pin{width:28px;height:50px;flex:none;margin-top:2px}
.clippy-msg b{color:#1a1a1a}
.clippy-x{position:absolute;top:3px;right:7px;border:0;background:none;font-size:18px;line-height:1;cursor:pointer;color:#aaa}
.clippy-x:hover{color:#333}
@media print{.clippy{display:none}}
</style>`;
