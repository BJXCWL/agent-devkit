"""Zero-dependency single-file HTML Review Workbench for Claude DevKit.

Generates self-contained, offline-ready HTML review pages with ZERO resident memory footprint:
  1. `plan`      — Render a concise JSON spec into an interactive Architecture & Plan Review HTML
                   (decision cards, inline-editable text with automatic diff, node/edge-anchored
                   diagram comments, freehand box/arrow/pin annotations, .excalidraw export, and
                   one-click compact Delta Markdown export for Claude Code).
  2. `prototype` — Inject a non-invasive Figma/Agentation-style review overlay into ANY existing
                   HTML prototype (Interact vs Annotate/Edit toggle, Desktop/Tablet/Mobile viewport
                   switcher, DOM element hover-highlight + anchored pins, inline copy editing with
                   diff tracking, region box selection, and one-click compact Delta export).
  3. `demo`      — Generate a ready-to-open unified demo combining Architecture + Prototype tabs.

Usage:
  python -X utf8 review_board.py plan <spec.json> -o <out.html> [--open]
  python -X utf8 review_board.py prototype <prototype.html> -o <out.html> [--title "页面名"] [--open]
  python -X utf8 review_board.py demo -o <demo.html> [--open]
"""
import argparse
import html
import json
import sys
import webbrowser
from pathlib import Path


# ---------- Shared Overlay Script & Styles for Prototype Annotation ----------

PROTOTYPE_OVERLAY_SNIPPET = r"""
<!-- claude-devkit:prototype-review-overlay:start -->
<style id="dk-proto-style">
  #dk-bar {
    position: fixed; top: 12px; left: 50%; transform: translateX(-50%); z-index: 2147483640;
    display: flex; align-items: center; gap: 6px; padding: 6px 10px;
    background: rgba(15, 23, 42, 0.94); color: #f8fafc; border: 1px solid rgba(148,163,184,0.28);
    border-radius: 999px; box-shadow: 0 12px 32px rgba(15,23,42,0.28);
    font: 500 12.5px/1.2 -apple-system, BlinkMacSystemFont, "Microsoft YaHei UI", "Segoe UI", sans-serif;
    backdrop-filter: blur(10px); user-select: none;
  }
  #dk-bar .dk-brand { font-weight: 700; color: #7dd3fc; padding: 0 6px; letter-spacing: 0.02em; }
  #dk-bar .dk-sep { width: 1px; height: 18px; background: rgba(148,163,184,0.28); margin: 0 2px; }
  #dk-bar button {
    all: unset; cursor: pointer; padding: 5px 10px; border-radius: 999px; color: #cbd5e1;
    font: 600 12px/1 -apple-system, BlinkMacSystemFont, "Microsoft YaHei UI", sans-serif;
    transition: background .15s, color .15s;
  }
  #dk-bar button:hover { background: rgba(255,255,255,0.1); color: #fff; }
  #dk-bar button.active { background: #2563eb; color: #fff; }
  #dk-bar button.dk-export { background: #059669; color: #fff; }
  #dk-bar button.dk-export:hover { background: #047857; }
  #dk-bar .dk-count {
    display: inline-block; min-width: 18px; padding: 1px 5px; margin-left: 4px;
    border-radius: 999px; background: rgba(255,255,255,0.2); text-align: center; font-size: 11px;
  }
  #dk-hover-box {
    position: fixed; pointer-events: none; z-index: 2147483635; display: none;
    border: 2px solid #2563eb; background: rgba(37, 99, 235, 0.08); border-radius: 4px;
  }
  #dk-hover-tag {
    position: absolute; top: -22px; left: -2px; padding: 2px 7px; border-radius: 4px;
    background: #2563eb; color: #fff; font: 600 11px/1.2 Consolas, monospace; white-space: nowrap;
  }
  #dk-drag-box {
    position: fixed; pointer-events: none; z-index: 2147483636; display: none;
    border: 2px dashed #e11d48; background: rgba(225, 29, 72, 0.09); border-radius: 4px;
  }
  .dk-pin {
    position: absolute; z-index: 2147483637; width: 24px; height: 24px; margin: -12px 0 0 -12px;
    border-radius: 999px 999px 999px 2px; background: #e11d48; color: #fff; border: 2px solid #fff;
    box-shadow: 0 4px 12px rgba(225,29,72,0.35); cursor: pointer;
    display: flex; align-items: center; justify-content: center;
    font: 700 11px/1 Consolas, monospace;
  }
  .dk-region-rect {
    position: absolute; z-index: 2147483636; pointer-events: none;
    border: 2px dashed #e11d48; background: rgba(225, 29, 72, 0.06); border-radius: 6px;
  }
  .dk-edited { outline: 2px solid #059669 !important; outline-offset: 2px; border-radius: 3px; }
  #dk-popover {
    position: fixed; z-index: 2147483645; width: 310px; padding: 12px; display: none;
    background: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; border-radius: 12px;
    box-shadow: 0 18px 40px rgba(15,23,42,0.22);
    font: 400 13px/1.4 -apple-system, BlinkMacSystemFont, "Microsoft YaHei UI", sans-serif;
  }
  #dk-popover .dk-pop-head { font: 600 11.5px/1.3 Consolas, monospace; color: #475569; margin-bottom: 6px; word-break: break-all; }
  #dk-popover textarea {
    width: 100%; height: 72px; padding: 8px; border: 1px solid #cbd5e1; border-radius: 8px;
    font: inherit; resize: vertical; box-sizing: border-box; color: #0f172a; background: #f8fafc;
  }
  #dk-popover .dk-pop-actions { display: flex; justify-content: flex-end; gap: 6px; margin-top: 8px; }
  #dk-popover button {
    padding: 5px 12px; border-radius: 7px; border: 1px solid #cbd5e1; background: #fff; cursor: pointer; font-size: 12px; font-weight: 600;
  }
  #dk-popover button.primary { background: #2563eb; border-color: #2563eb; color: #fff; }
  #dk-popover button.danger { color: #e11d48; border-color: #fecdd3; }
  #dk-modal-bg {
    position: fixed; inset: 0; z-index: 2147483646; background: rgba(15,23,42,0.55); display: none;
    align-items: center; justify-content: center;
  }
  #dk-modal {
    width: min(680px, 92vw); max-height: 82vh; background: #0f172a; color: #e2e8f0;
    border: 1px solid #334155; border-radius: 14px; padding: 18px; display: flex; flex-direction: column; gap: 10px;
    font-family: -apple-system, BlinkMacSystemFont, "Microsoft YaHei UI", sans-serif;
  }
  #dk-modal pre {
    margin: 0; padding: 12px; background: #020617; border: 1px solid #1e293b; border-radius: 8px;
    overflow: auto; max-height: 55vh; white-space: pre-wrap; font: 12.5px/1.55 Consolas, monospace; color: #e2e8f0;
  }
  #dk-modal .dk-m-foot { display: flex; justify-content: space-between; align-items: center; }
  #dk-modal button {
    padding: 6px 14px; border-radius: 8px; border: 1px solid #475569; background: #1e293b; color: #f8fafc; cursor: pointer; font-weight: 600;
  }
  #dk-modal button.primary { background: #059669; border-color: #059669; }
</style>
<div id="dk-bar" data-dk-ui="1">
  <span class="dk-brand">DevKit 原型评审</span>
  <span class="dk-sep"></span>
  <button id="dk-mode-interact" class="active" title="正常点击体验原型交互">交互</button>
  <button id="dk-mode-pin" title="点击任意组件插图钉批注">标组件</button>
  <button id="dk-mode-region" title="拖拽框选任意区域写意见">框区域</button>
  <button id="dk-mode-text" title="点击文案直接原地改字并自动记录 Diff">改文案</button>
  <span class="dk-sep"></span>
  <button id="dk-export-btn" class="dk-export">复制 Delta<span class="dk-count" id="dk-cnt">0</span></button>
</div>
<div id="dk-hover-box" data-dk-ui="1"><span id="dk-hover-tag"></span></div>
<div id="dk-drag-box" data-dk-ui="1"></div>
<div id="dk-popover" data-dk-ui="1">
  <div class="dk-pop-head" id="dk-pop-target"></div>
  <textarea id="dk-pop-text" placeholder="写下你的修改意见或 Taste 要求（简短一句即可）..."></textarea>
  <div class="dk-pop-actions">
    <button id="dk-pop-del" class="danger" style="display:none">删除</button>
    <button id="dk-pop-cancel">取消</button>
    <button id="dk-pop-save" class="primary">保存批注</button>
  </div>
</div>
<div id="dk-modal-bg" data-dk-ui="1">
  <div id="dk-modal">
    <div style="font-weight:700;font-size:15px;">原型评审 Delta 修订包（精简格式 · 直接贴给 Claude Code）</div>
    <pre id="dk-delta-out"></pre>
    <div class="dk-m-foot">
      <span id="dk-copy-tip" style="font-size:12px;color:#94a3b8;">仅包含变更差值与精准组件锚点</span>
      <div style="display:flex;gap:8px;">
        <button id="dk-modal-close">关闭</button>
        <button id="dk-modal-copy" class="primary">一键复制</button>
      </div>
    </div>
  </div>
</div>
<script id="dk-proto-script">
(function() {
  var state = { mode: 'interact', pins: [], textEdits: new Map(), activePin: null, drag: null };
  var titleText = __DK_PROTO_TITLE__;
  var bar = document.getElementById('dk-bar');
  var hoverBox = document.getElementById('dk-hover-box');
  var hoverTag = document.getElementById('dk-hover-tag');
  var dragBox = document.getElementById('dk-drag-box');
  var pop = document.getElementById('dk-popover');
  var popTarget = document.getElementById('dk-pop-target');
  var popText = document.getElementById('dk-pop-text');
  var popDel = document.getElementById('dk-pop-del');
  var cnt = document.getElementById('dk-cnt');

  function isUi(el) { return !el || (el.closest && el.closest('[data-dk-ui="1"], .dk-pin, .dk-region-rect')); }
  function describeEl(el) {
    if (!el) return 'page';
    var slot = el.getAttribute && (el.getAttribute('data-slot') || el.getAttribute('data-testid') || el.id);
    var tag = el.tagName ? el.tagName.toLowerCase() : 'el';
    var cls = (el.className && typeof el.className === 'string') ? el.className.trim().split(/\s+/).filter(function(c){return c && !c.startsWith('dk-');}).slice(0,2).join('.') : '';
    var txt = (el.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 24);
    var anchor = slot ? (tag + '[#' + slot + ']') : (cls ? (tag + '.' + cls) : tag);
    return txt ? (anchor + ' "' + txt + '"') : anchor;
  }
  function updateCount() {
    var n = state.pins.length + state.textEdits.size;
    cnt.textContent = String(n);
    try { window.parent.postMessage({ type: 'dk-proto-delta', delta: buildDelta(), count: n }, '*'); } catch (e) {}
  }
  function setMode(m) {
    state.mode = m;
    ['interact','pin','region','text'].forEach(function(k) {
      document.getElementById('dk-mode-' + k).classList.toggle('active', k === m);
    });
    hoverBox.style.display = 'none';
    document.body.style.cursor = m === 'interact' ? '' : (m === 'region' ? 'crosshair' : 'pointer');
  }
  ['interact','pin','region','text'].forEach(function(k) {
    document.getElementById('dk-mode-' + k).addEventListener('click', function() { setMode(k); });
  });

  document.addEventListener('mousemove', function(e) {
    if (state.mode === 'region' && state.drag) {
      var x = Math.min(e.clientX, state.drag.x0), y = Math.min(e.clientY, state.drag.y0);
      var w = Math.abs(e.clientX - state.drag.x0), h = Math.abs(e.clientY - state.drag.y0);
      Object.assign(dragBox.style, { display: 'block', left: x + 'px', top: y + 'px', width: w + 'px', height: h + 'px' });
      return;
    }
    if (state.mode !== 'pin' && state.mode !== 'text') return;
    var el = document.elementFromPoint(e.clientX, e.clientY);
    if (isUi(el) || el === document.body || el === document.documentElement) { hoverBox.style.display = 'none'; return; }
    var r = el.getBoundingClientRect();
    Object.assign(hoverBox.style, { display: 'block', left: r.left + 'px', top: r.top + 'px', width: r.width + 'px', height: r.height + 'px' });
    hoverTag.textContent = (state.mode === 'text' ? '改字 · ' : '标注 · ') + describeEl(el);
  }, true);

  document.addEventListener('mousedown', function(e) {
    if (state.mode !== 'region' || isUi(e.target)) return;
    e.preventDefault(); e.stopPropagation();
    state.drag = { x0: e.clientX, y0: e.clientY };
  }, true);

  document.addEventListener('mouseup', function(e) {
    if (state.mode !== 'region' || !state.drag) return;
    var x = Math.min(e.clientX, state.drag.x0), y = Math.min(e.clientY, state.drag.y0);
    var w = Math.abs(e.clientX - state.drag.x0), h = Math.abs(e.clientY - state.drag.y0);
    state.drag = null;
    dragBox.style.display = 'none';
    if (w < 16 || h < 16) return;
    var px = x + window.scrollX, py = y + window.scrollY;
    var rectEl = document.createElement('div');
    rectEl.className = 'dk-region-rect';
    Object.assign(rectEl.style, { left: px + 'px', top: py + 'px', width: w + 'px', height: h + 'px' });
    document.body.appendChild(rectEl);
    openPinPopover({ kind: 'region', target: '区域(' + Math.round(x) + ',' + Math.round(y) + ' ' + Math.round(w) + 'x' + Math.round(h) + ' @' + window.innerWidth + 'px)', x: px + w, y: py, rectEl: rectEl }, e.clientX, e.clientY);
  }, true);

  document.addEventListener('click', function(e) {
    if (isUi(e.target)) return;
    if (state.mode === 'pin') {
      e.preventDefault(); e.stopPropagation();
      var el = e.target;
      openPinPopover({ kind: 'element', target: describeEl(el) + ' @' + window.innerWidth + 'px', x: e.pageX, y: e.pageY }, e.clientX, e.clientY);
    } else if (state.mode === 'text') {
      e.preventDefault(); e.stopPropagation();
      var el = e.target;
      if (!el.dataset.dkOrigText) el.dataset.dkOrigText = (el.innerText || '').trim();
      el.contentEditable = 'true';
      el.focus();
      el.addEventListener('blur', function onBlur() {
        el.contentEditable = 'false';
        el.removeEventListener('blur', onBlur);
        var now = (el.innerText || '').trim();
        var orig = el.dataset.dkOrigText || '';
        if (now !== orig) {
          el.classList.add('dk-edited');
          state.textEdits.set(el, { anchor: describeEl(el).split(' "')[0], orig: orig, now: now });
        } else {
          el.classList.remove('dk-edited');
          state.textEdits.delete(el);
        }
        updateCount();
      });
    }
  }, true);

  function renderPins() {
    document.querySelectorAll('.dk-pin').forEach(function(n) { n.remove(); });
    state.pins.forEach(function(p, idx) {
      var b = document.createElement('div');
      b.className = 'dk-pin';
      b.textContent = String(idx + 1);
      b.title = p.target + ': ' + p.note;
      b.style.left = p.x + 'px';
      b.style.top = p.y + 'px';
      b.addEventListener('click', function(ev) {
        ev.stopPropagation();
        openPinPopover(p, ev.clientX, ev.clientY, true);
      });
      document.body.appendChild(b);
    });
    updateCount();
  }

  function openPinPopover(pin, cx, cy, existing) {
    state.activePin = { pin: pin, existing: !!existing };
    popTarget.textContent = pin.target;
    popText.value = pin.note || '';
    popDel.style.display = existing ? 'inline-block' : 'none';
    pop.style.left = Math.min(cx + 12, window.innerWidth - 330) + 'px';
    pop.style.top = Math.min(cy + 12, window.innerHeight - 190) + 'px';
    pop.style.display = 'block';
    popText.focus();
  }
  function closePop() {
    if (state.activePin && !state.activePin.existing && state.activePin.pin.rectEl) {
      state.activePin.pin.rectEl.remove();
    }
    state.activePin = null;
    pop.style.display = 'none';
  }
  document.getElementById('dk-pop-cancel').addEventListener('click', closePop);
  document.getElementById('dk-pop-del').addEventListener('click', function() {
    if (!state.activePin) return;
    var p = state.activePin.pin;
    if (p.rectEl) p.rectEl.remove();
    state.pins = state.pins.filter(function(item) { return item !== p; });
    state.activePin = null;
    pop.style.display = 'none';
    renderPins();
  });
  document.getElementById('dk-pop-save').addEventListener('click', function() {
    if (!state.activePin) return;
    var note = popText.value.trim();
    if (!note) { closePop(); return; }
    state.activePin.pin.note = note;
    if (!state.activePin.existing) state.pins.push(state.activePin.pin);
    state.activePin = null;
    pop.style.display = 'none';
    renderPins();
  });

  function buildDelta() {
    var lines = ['## 原型评审修订包：' + titleText];
    if (state.textEdits.size) {
      lines.push('### 文案直改（' + state.textEdits.size + ' 处）');
      var i = 1;
      state.textEdits.forEach(function(e) {
        lines.push(i++ + '. [' + e.anchor + '] "' + e.orig + '" -> "' + e.now + '"');
      });
    }
    if (state.pins.length) {
      lines.push('### 页面组件 / 区域标注（' + state.pins.length + ' 处）');
      state.pins.forEach(function(p, idx) {
        lines.push((idx + 1) + '. [' + p.target + '] ' + p.note);
      });
    }
    if (!state.textEdits.size && !state.pins.length) {
      lines.push('- 原型整体认可，无修改项（Approve）。');
    }
    return lines.join('\n');
  }

  var modalBg = document.getElementById('dk-modal-bg');
  var deltaOut = document.getElementById('dk-delta-out');
  var copyTip = document.getElementById('dk-copy-tip');
  document.getElementById('dk-export-btn').addEventListener('click', function() {
    deltaOut.textContent = buildDelta();
    copyTip.textContent = '仅包含变更差值与精准组件锚点';
    modalBg.style.display = 'flex';
  });
  document.getElementById('dk-modal-close').addEventListener('click', function() { modalBg.style.display = 'none'; });
  document.getElementById('dk-modal-copy').addEventListener('click', function() {
    navigator.clipboard.writeText(deltaOut.textContent).then(function() {
      copyTip.textContent = '已复制到剪贴板，直接粘贴给 Claude Code 即可！';
    }).catch(function() {
      copyTip.textContent = '请全选上方文本框手动复制';
    });
  });
})();
</script>
<!-- claude-devkit:prototype-review-overlay:end -->
"""


def inject_prototype_overlay(source_html: str, title: str = "UI 原型") -> str:
    """Inject the non-invasive interactive annotation overlay into any standalone HTML prototype."""
    snippet = PROTOTYPE_OVERLAY_SNIPPET.replace("__DK_PROTO_TITLE__", json.dumps(title, ensure_ascii=False))
    if "</body>" in source_html.lower():
        idx = source_html.lower().rfind("</body>")
        return source_html[:idx] + snippet + "\n" + source_html[idx:]
    return source_html + "\n" + snippet


# ---------- Architecture & Plan Review Workbench HTML ----------

PLAN_BOARD_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>__TITLE__ — Claude DevKit 方案与原型评审台</title>
<style>
  :root {
    --bg: #f8fafc; --surface: #ffffff; --surface-2: #f1f5f9; --border: #e2e8f0;
    --text: #0f172a; --muted: #475569; --accent: #2563eb; --accent-soft: #eff6ff;
    --ok: #059669; --warn: #d97706; --danger: #e11d48; --mono: "Cascadia Code", "JetBrains Mono", Consolas, monospace;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; background: var(--bg); color: var(--text);
    font: 14px/1.55 -apple-system, BlinkMacSystemFont, "Microsoft YaHei UI", "Segoe UI", sans-serif;
  }
  .topbar {
    position: sticky; top: 0; z-index: 40; display: flex; align-items: center; justify-content: space-between;
    gap: 12px; padding: 12px 24px; background: rgba(255,255,255,0.92); backdrop-filter: blur(10px);
    border-bottom: 1px solid var(--border);
  }
  .topbar-left { display: flex; align-items: center; gap: 14px; min-width: 0; }
  .badge { font: 700 11px/1 var(--mono); padding: 4px 8px; border-radius: 6px; background: var(--accent-soft); color: var(--accent); }
  .doc-title { font-size: 16px; font-weight: 700; margin: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .tabs { display: flex; gap: 4px; background: var(--surface-2); padding: 3px; border-radius: 9px; }
  .tab-btn {
    border: none; background: transparent; padding: 6px 14px; border-radius: 7px; cursor: pointer;
    font-weight: 600; font-size: 13px; color: var(--muted);
  }
  .tab-btn.active { background: var(--surface); color: var(--text); box-shadow: 0 1px 3px rgba(15,23,42,0.08); }
  .topbar-actions { display: flex; align-items: center; gap: 8px; }
  .btn {
    border: 1px solid var(--border); background: var(--surface); color: var(--text);
    padding: 7px 13px; border-radius: 8px; cursor: pointer; font-weight: 600; font-size: 12.5px;
  }
  .btn:hover { background: var(--surface-2); }
  .btn-primary { background: var(--ok); border-color: var(--ok); color: #fff; }
  .btn-primary:hover { background: #047857; }
  .pill-cnt { display: inline-block; margin-left: 5px; padding: 1px 6px; border-radius: 999px; background: rgba(255,255,255,0.22); font-size: 11px; }

  .wrap { max-width: 1240px; margin: 0 auto; padding: 20px 24px 56px; }
  .goal-box {
    background: var(--surface); border: 1px solid var(--border); border-left: 4px solid var(--accent);
    border-radius: 10px; padding: 14px 18px; margin-bottom: 18px;
  }
  .goal-label { font-size: 11.5px; font-weight: 700; color: var(--accent); text-transform: uppercase; letter-spacing: 0.06em; margin-bottom: 4px; }
  .editable { padding: 2px 4px; border-radius: 4px; outline: none; transition: background .15s; }
  .editable:hover { background: #f1f5f9; cursor: text; }
  .editable:focus { background: #eff6ff; box-shadow: 0 0 0 2px #93c5fd; }
  .edited-mark { background: #ecfdf5 !important; box-shadow: inset 0 0 0 1px #6ee7b7; }
  .diff-hint { display: inline-block; margin-left: 6px; font: 11px/1.2 var(--mono); color: var(--ok); }

  .section-title { font-size: 14px; font-weight: 700; margin: 20px 0 10px; display: flex; align-items: center; justify-content: space-between; }
  .options-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }
  .opt-card {
    background: var(--surface); border: 2px solid var(--border); border-radius: 12px; padding: 14px 16px;
    cursor: pointer; transition: border-color .15s, box-shadow .15s;
  }
  .opt-card.selected { border-color: var(--accent); background: #fafcff; box-shadow: 0 6px 20px rgba(37,99,235,0.1); }
  .opt-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
  .opt-name { font-weight: 700; font-size: 14.5px; }
  .opt-tag { font-size: 11px; font-weight: 600; padding: 2px 7px; border-radius: 999px; background: var(--surface-2); color: var(--muted); }
  .opt-card.selected .opt-tag { background: var(--accent); color: #fff; }
  .opt-meta { display: flex; gap: 10px; font-size: 12px; color: var(--muted); margin-top: 8px; }

  /* Interactive Architecture Canvas */
  .canvas-card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px; overflow: hidden;
  }
  .canvas-bar {
    display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 14px;
    background: var(--surface-2); border-bottom: 1px solid var(--border); flex-wrap: wrap;
  }
  .tool-group { display: flex; gap: 5px; align-items: center; }
  .tool-btn {
    border: 1px solid var(--border); background: var(--surface); color: var(--text); padding: 4px 10px;
    border-radius: 7px; cursor: pointer; font-size: 12px; font-weight: 600;
  }
  .tool-btn.active { background: var(--accent); border-color: var(--accent); color: #fff; }
  .canvas-stage { position: relative; background: radial-gradient(#cbd5e1 1px, transparent 1px) 0 0 / 20px 20px #ffffff; overflow: auto; }
  .canvas-stage svg { display: block; width: 100%; height: auto; }
  .arch-node { cursor: pointer; }
  .arch-node:hover rect { stroke: #2563eb; stroke-width: 2.2; }
  .arch-node.has-note rect { stroke: #e11d48; stroke-width: 2.2; }
  .arch-edge { cursor: pointer; }
  .arch-edge:hover path { stroke: #2563eb; stroke-width: 3; }

  /* Checklist / Spec / Tasks */
  .list-card { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; overflow: hidden; }
  .list-row {
    display: grid; grid-template-columns: 76px 1fr auto; align-items: center; gap: 10px;
    padding: 10px 14px; border-bottom: 1px solid var(--border);
  }
  .list-row:last-child { border-bottom: none; }
  .list-row.deleted .row-text { text-decoration: line-through; color: #94a3b8; }
  .row-id { font: 700 11.5px/1 var(--mono); color: var(--muted); }
  .row-actions { display: flex; gap: 4px; }
  .mini-btn {
    border: 1px solid var(--border); background: var(--surface); border-radius: 6px; padding: 3px 8px;
    font-size: 11.5px; cursor: pointer; color: var(--muted);
  }
  .mini-btn:hover { background: var(--surface-2); color: var(--text); }
  .mini-btn.active-del { background: #fff1f2; border-color: #fecdd3; color: var(--danger); }
  .row-note-pill {
    grid-column: 2 / 4; font-size: 12px; color: #be123c; background: #fff1f2; border: 1px solid #fecdd3;
    padding: 4px 10px; border-radius: 6px; margin-top: 2px;
  }

  /* Prototype iframe container */
  .proto-shell { display: none; flex-direction: column; gap: 12px; }
  .proto-toolbar {
    display: flex; align-items: center; justify-content: space-between; background: var(--surface);
    border: 1px solid var(--border); border-radius: 10px; padding: 8px 14px;
  }
  .proto-frame-wrap {
    display: flex; justify-content: center; background: #e2e8f0; border-radius: 12px; padding: 14px;
    border: 1px solid var(--border);
  }
  #proto-iframe {
    width: 100%; height: 720px; border: 1px solid #cbd5e1; border-radius: 10px; background: #fff;
    transition: width .2s ease;
  }

  /* Popover & Export Modal */
  .popover {
    position: fixed; z-index: 90; width: 320px; padding: 12px; background: #fff; border: 1px solid #cbd5e1;
    border-radius: 12px; box-shadow: 0 18px 40px rgba(15,23,42,0.2); display: none;
  }
  .popover textarea, .popover input {
    width: 100%; padding: 7px 9px; border: 1px solid #cbd5e1; border-radius: 8px; font: inherit; margin-top: 6px;
  }
  .modal-bg {
    position: fixed; inset: 0; z-index: 100; background: rgba(15,23,42,0.55); display: none;
    align-items: center; justify-content: center;
  }
  .modal {
    width: min(720px, 92vw); max-height: 84vh; background: #0f172a; color: #e2e8f0; border: 1px solid #334155;
    border-radius: 14px; padding: 18px; display: flex; flex-direction: column; gap: 10px;
  }
  .modal pre {
    margin: 0; padding: 12px; background: #020617; border: 1px solid #1e293b; border-radius: 8px;
    overflow: auto; max-height: 56vh; white-space: pre-wrap; font: 12.5px/1.55 var(--mono);
  }
</style>
</head>
<body>
  <div class="topbar">
    <div class="topbar-left">
      <span class="badge">DEVKIT REVIEW</span>
      <h1 class="doc-title" id="h-title"></h1>
    </div>
    <div class="tabs" id="tab-bar" style="display:none">
      <button class="tab-btn active" data-tab="plan">技术架构与方案</button>
      <button class="tab-btn" data-tab="proto">交互原型标注</button>
    </div>
    <div class="topbar-actions">
      <button class="btn" id="btn-excalidraw" title="导出标准 .excalidraw 文件，可拖入 excalidraw.com 深度绘制">导出 .excalidraw</button>
      <button class="btn btn-primary" id="btn-export">复制 Delta 修订包<span class="pill-cnt" id="total-cnt">0</span></button>
    </div>
  </div>

  <div class="wrap">
    <!-- Tab 1: Architecture & Plan -->
    <div id="view-plan">
      <div class="goal-box">
        <div class="goal-label">一句话目标（点击文字可直接修改）</div>
        <div id="goal-text" class="editable" contenteditable="true"></div>
      </div>

      <div class="section-title"><span>1. 方案权衡与拍板（点击卡片选择）</span><span style="font-size:12px;color:var(--muted)">发挥个人 Taste 拍板方向</span></div>
      <div class="options-grid" id="options-grid"></div>

      <div class="section-title">
        <span>2. 可标注技术架构图</span>
        <span style="font-size:12px;color:var(--muted)">点击节点/连线直接改名或贴批注 · 拖拽框选或画箭头标问题</span>
      </div>
      <div class="canvas-card">
        <div class="canvas-bar">
          <div class="tool-group">
            <button class="tool-btn active" data-tool="select">↖ 选节点/连线</button>
            <button class="tool-btn" data-tool="box">▢ 框选区域</button>
            <button class="tool-btn" data-tool="arrow">↗ 画箭头</button>
            <button class="tool-btn" data-tool="pin">💬 自由便签</button>
            <button class="tool-btn" id="btn-undo-draw">↩ 撤销涂鸦</button>
          </div>
          <span style="font-size:12px;color:var(--muted)" id="canvas-hint">点击任意节点或连线即可锚定批注</span>
        </div>
        <div class="canvas-stage" id="canvas-stage">
          <svg id="arch-svg" viewBox="0 0 1020 355" xmlns="http://www.w3.org/2000/svg"></svg>
        </div>
      </div>

      <div class="section-title"><span>3. 验收标准与原子任务（点击原地改字 · 右侧标删/批注）</span></div>
      <div class="list-card" id="items-list"></div>
    </div>

    <!-- Tab 2: Interactive Prototype -->
    <div id="view-proto" class="proto-shell">
      <div class="proto-toolbar">
        <div class="tool-group">
          <strong style="font-size:13px;">视口预览：</strong>
          <button class="tool-btn active" data-vp="100%">桌面 100%</button>
          <button class="tool-btn" data-vp="820px">平板 820px</button>
          <button class="tool-btn" data-vp="390px">手机 390px</button>
        </div>
        <span style="font-size:12px;color:var(--muted)">在下方原型顶部工具条切换「交互 / 标组件 / 框区域 / 改文案」，改动会自动汇总到右上角总 Delta</span>
      </div>
      <div class="proto-frame-wrap">
        <iframe id="proto-iframe" title="交互原型预览"></iframe>
      </div>
    </div>
  </div>

  <!-- Node / Edge / Item Popover -->
  <div class="popover" id="pop">
    <div style="font:700 12px/1.3 var(--mono);color:#475569;" id="pop-head"></div>
    <input id="pop-rename" placeholder="如需改名直接改（留空保持原名）" style="display:none" />
    <textarea id="pop-note" rows="3" placeholder="输入简短批注或修改意见..."></textarea>
    <div style="display:flex;justify-content:flex-end;gap:6px;margin-top:8px;">
      <button class="btn" id="pop-del" style="color:var(--danger);display:none">清除</button>
      <button class="btn" id="pop-cancel">取消</button>
      <button class="btn btn-primary" id="pop-save">保存</button>
    </div>
  </div>

  <!-- Export Delta Modal -->
  <div class="modal-bg" id="modal-bg">
    <div class="modal">
      <div style="font-weight:700;font-size:15px;">精简 Delta 修订包（直接粘贴给 Claude Code · 省 90% 额度）</div>
      <pre id="delta-pre"></pre>
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <span id="copy-status" style="font-size:12px;color:#94a3b8;">只包含你的拍板、文字 Diff 与精准节点/组件锚点</span>
        <div style="display:flex;gap:8px;">
          <button class="btn" id="modal-close">关闭</button>
          <button class="btn btn-primary" id="modal-copy">一键复制</button>
        </div>
      </div>
    </div>
  </div>

<script>
const SPEC = __SPEC_JSON__;
const PROTO_HTML = __PROTO_HTML_JSON__;

const state = {
  selectedOption: (SPEC.options && SPEC.options.find(o => o.recommended)?.id) || (SPEC.options?.[0]?.id || ''),
  goalOrig: SPEC.goal || '',
  goalNow: SPEC.goal || '',
  itemEdits: {},   // id -> { orig, now, deleted, note }
  nodeNotes: {},   // id -> { origLabel, newLabel, note }
  edgeNotes: {},   // id -> { note }
  drawings: [],    // { kind: 'box'|'arrow'|'pin', x1, y1, x2, y2, note }
  tool: 'select',
  protoDelta: '',
  protoCount: 0,
  activePop: null,
};

document.getElementById('h-title').textContent = SPEC.title || '方案评审';
const goalEl = document.getElementById('goal-text');
goalEl.textContent = state.goalOrig;
goalEl.addEventListener('input', () => {
  state.goalNow = goalEl.innerText.trim();
  goalEl.classList.toggle('edited-mark', state.goalNow !== state.goalOrig);
  updateCount();
});

// Tabs if prototype embedded
if (PROTO_HTML) {
  document.getElementById('tab-bar').style.display = 'flex';
  const iframe = document.getElementById('proto-iframe');
  iframe.srcdoc = PROTO_HTML;
  document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tab-btn').forEach(b => b.classList.toggle('active', b === btn));
      const t = btn.dataset.tab;
      document.getElementById('view-plan').style.display = t === 'plan' ? 'block' : 'none';
      document.getElementById('view-proto').style.display = t === 'proto' ? 'flex' : 'none';
    });
  });
  document.querySelectorAll('[data-vp]').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('[data-vp]').forEach(b => b.classList.toggle('active', b === btn));
      iframe.style.width = btn.dataset.vp;
    });
  });
  window.addEventListener('message', (ev) => {
    if (ev.data && ev.data.type === 'dk-proto-delta') {
      state.protoDelta = ev.data.delta || '';
      state.protoCount = ev.data.count || 0;
      updateCount();
    }
  });
}

// Render Decision Options
function renderOptions() {
  const grid = document.getElementById('options-grid');
  grid.innerHTML = '';
  (SPEC.options || []).forEach(opt => {
    const card = document.createElement('div');
    card.className = 'opt-card' + (state.selectedOption === opt.id ? ' selected' : '');
    card.innerHTML = `
      <div class="opt-head">
        <span class="opt-name">${opt.name}</span>
        <span class="opt-tag">${state.selectedOption === opt.id ? '已选定' : (opt.recommended ? '推荐' : '候选')}</span>
      </div>
      <div style="font-size:13px;color:#334155;">${opt.summary}</div>
      <div class="opt-meta">
        <span>工作量：<b>${opt.effort || '-'}</b></span>
        <span>收益：<b>${opt.gain || '-'}</b></span>
        <span>可逆性：<b>${opt.reversibility || '-'}</b></span>
      </div>`;
    card.addEventListener('click', () => { state.selectedOption = opt.id; renderOptions(); updateCount(); });
    grid.appendChild(card);
  });
}

// Render Checklist Items (AC + Tasks)
function renderItems() {
  const box = document.getElementById('items-list');
  box.innerHTML = '';
  (SPEC.items || []).forEach(it => {
    const ed = state.itemEdits[it.id] || { orig: it.text, now: it.text, deleted: false, note: '' };
    state.itemEdits[it.id] = ed;
    const row = document.createElement('div');
    row.className = 'list-row' + (ed.deleted ? ' deleted' : '');
    const textDiv = document.createElement('div');
    textDiv.className = 'row-text editable' + (ed.now !== ed.orig ? ' edited-mark' : '');
    textDiv.contentEditable = 'true';
    textDiv.textContent = ed.now;
    textDiv.addEventListener('input', () => {
      ed.now = textDiv.innerText.trim();
      textDiv.classList.toggle('edited-mark', ed.now !== ed.orig);
      updateCount();
    });
    const acts = document.createElement('div');
    acts.className = 'row-actions';
    const noteBtn = document.createElement('button');
    noteBtn.className = 'mini-btn';
    noteBtn.textContent = ed.note ? '已批注' : '批注';
    noteBtn.addEventListener('click', (ev) => openPop({ kind: 'item', id: it.id, head: '条目 ' + it.id, note: ed.note }, ev.clientX, ev.clientY));
    const delBtn = document.createElement('button');
    delBtn.className = 'mini-btn' + (ed.deleted ? ' active-del' : '');
    delBtn.textContent = ed.deleted ? '已标删' : '删掉';
    delBtn.addEventListener('click', () => { ed.deleted = !ed.deleted; renderItems(); updateCount(); });
    acts.append(noteBtn, delBtn);

    const idSpan = document.createElement('span');
    idSpan.className = 'row-id';
    idSpan.textContent = it.id;
    row.append(idSpan, textDiv, acts);
    if (ed.note) {
      const np = document.createElement('div');
      np.className = 'row-note-pill';
      np.textContent = '批注：' + ed.note;
      row.appendChild(np);
    }
    box.appendChild(row);
  });
}

// Render Interactive Architecture SVG
const COLORS = {
  entry: ['#eff6ff', '#2563eb'],
  core: ['#ecfdf5', '#059669'],
  gate: ['#fff1f2', '#e11d48'],
  worker: ['#fffbeb', '#d97706'],
  store: ['#f5f3ff', '#7c3aed']
};

function renderArch() {
  const svg = document.getElementById('arch-svg');
  const nodes = SPEC.diagram?.nodes || [];
  const edges = SPEC.diagram?.edges || [];
  const byId = Object.fromEntries(nodes.map(n => [n.id, n]));
  const ns = 'http://www.w3.org/2000/svg';
  svg.innerHTML = '';

  const defs = document.createElementNS(ns, 'defs');
  defs.innerHTML = `
    <marker id="ah" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#475569"/>
    </marker>
    <marker id="ah-red" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#e11d48"/>
    </marker>`;
  svg.appendChild(defs);

  // Edges (border-anchored with crisp label halo)
  edges.forEach(e => {
    const a = byId[e.from], b = byId[e.to];
    if (!a || !b) return;
    const aw = a.w || 164, ah = a.h || 62, bw = b.w || 164, bh = b.h || 62;
    const acx = a.x + aw / 2, acy = a.y + ah / 2;
    const bcx = b.x + bw / 2, bcy = b.y + bh / 2;
    const dx = bcx - acx, dy = bcy - acy;
    let ax, ay, bx, by, d, lx, ly;
    if (Math.abs(dx) >= Math.abs(dy)) {
      ax = dx >= 0 ? a.x + aw : a.x;
      ay = acy;
      bx = dx >= 0 ? b.x - 3 : b.x + bw + 3;
      by = bcy;
      const mx = (ax + bx) / 2;
      d = Math.abs(ay - by) < 12 ? `M ${ax} ${ay} L ${bx} ${by}` : `M ${ax} ${ay} L ${mx} ${ay} L ${mx} ${by} L ${bx} ${by}`;
      lx = mx; ly = (ay + by) / 2 - 8;
    } else {
      ax = acx; ay = dy >= 0 ? a.y + ah : a.y;
      bx = bcx; by = dy >= 0 ? b.y - 3 : b.y + bh + 3;
      const my = (ay + by) / 2;
      d = Math.abs(ax - bx) < 12 ? `M ${ax} ${ay} L ${bx} ${by}` : `M ${ax} ${ay} L ${ax} ${my} L ${bx} ${my} L ${bx} ${by}`;
      lx = (ax + bx) / 2; ly = my - 6;
    }
    const g = document.createElementNS(ns, 'g');
    g.classList.add('arch-edge');
    const en = state.edgeNotes[e.id];
    const stroke = en ? '#e11d48' : (e.dashed ? '#64748b' : '#334155');
    const path = document.createElementNS(ns, 'path');
    path.setAttribute('d', d); path.setAttribute('fill', 'none');
    path.setAttribute('stroke', stroke); path.setAttribute('stroke-width', en ? '2.5' : '1.9');
    if (e.dashed) path.setAttribute('stroke-dasharray', '5,4');
    path.setAttribute('marker-end', en ? 'url(#ah-red)' : 'url(#ah)');
    g.appendChild(path);
    if (e.label || en) {
      const lbl = document.createElementNS(ns, 'text');
      lbl.setAttribute('x', lx); lbl.setAttribute('y', ly); lbl.setAttribute('text-anchor', 'middle');
      lbl.setAttribute('font-size', '11.5'); lbl.setAttribute('fill', en ? '#be123c' : '#334155');
      lbl.setAttribute('font-weight', '600');
      lbl.setAttribute('style', 'paint-order:stroke;stroke:#ffffff;stroke-width:5px;stroke-linejoin:round;');
      lbl.textContent = en ? `${e.label || ''} [已标]` : e.label;
      g.appendChild(lbl);
    }
    g.addEventListener('click', (ev) => {
      if (state.tool !== 'select') return;
      ev.stopPropagation();
      openPop({ kind: 'edge', id: e.id, head: `连线 ${e.from} → ${e.to}`, note: en?.note || '' }, ev.clientX, ev.clientY);
    });
    svg.appendChild(g);
  });

  // Nodes
  nodes.forEach(n => {
    const w = n.w || 164, h = n.h || 62;
    const [fill, stroke] = COLORS[n.kind] || COLORS.core;
    const nn = state.nodeNotes[n.id];
    const g = document.createElementNS(ns, 'g');
    g.classList.add('arch-node');
    if (nn) g.classList.add('has-note');
    g.setAttribute('transform', `translate(${n.x}, ${n.y})`);
    g.innerHTML = `
      <rect width="${w}" height="${h}" rx="10" fill="${fill}" stroke="${stroke}" stroke-width="1.6"/>
      <text x="${w/2}" y="26" text-anchor="middle" font-size="13.5" font-weight="700" fill="#0f172a">${nn?.newLabel || n.label}</text>
      <text x="${w/2}" y="46" text-anchor="middle" font-size="11" fill="#475569">${n.sub || ''}</text>
      ${nn ? `<circle cx="${w - 8}" cy="8" r="7" fill="#e11d48"/><text x="${w - 8}" y="11.5" text-anchor="middle" font-size="10" fill="#fff" font-weight="700">!</text>` : ''}
    `;
    g.addEventListener('click', (ev) => {
      if (state.tool !== 'select') return;
      ev.stopPropagation();
      openPop({ kind: 'node', id: n.id, head: `节点 [${n.id}] ${n.label}`, origLabel: n.label, newLabel: nn?.newLabel || n.label, note: nn?.note || '' }, ev.clientX, ev.clientY);
    });
    svg.appendChild(g);
  });

  // Freehand Overlay Drawings
  state.drawings.forEach((dr, idx) => {
    const g = document.createElementNS(ns, 'g');
    if (dr.kind === 'box') {
      const rx = Math.min(dr.x1, dr.x2), ry = Math.min(dr.y1, dr.y2);
      const rw = Math.abs(dr.x2 - dr.x1), rh = Math.abs(dr.y2 - dr.y1);
      g.innerHTML = `<rect x="${rx}" y="${ry}" width="${rw}" height="${rh}" rx="6" fill="rgba(225,29,72,0.06)" stroke="#e11d48" stroke-width="2" stroke-dasharray="6,4"/>
        <text x="${rx + 6}" y="${ry - 6}" font-size="11.5" font-weight="700" fill="#be123c">#${idx+1} ${dr.note}</text>`;
    } else if (dr.kind === 'arrow') {
      g.innerHTML = `<line x1="${dr.x1}" y1="${dr.y1}" x2="${dr.x2}" y2="${dr.y2}" stroke="#e11d48" stroke-width="2.4" marker-end="url(#ah-red)"/>
        <text x="${(dr.x1+dr.x2)/2}" y="${(dr.y1+dr.y2)/2 - 6}" text-anchor="middle" font-size="11.5" font-weight="700" fill="#be123c">#${idx+1} ${dr.note}</text>`;
    } else {
      g.innerHTML = `<circle cx="${dr.x1}" cy="${dr.y1}" r="10" fill="#e11d48"/><text x="${dr.x1}" y="${dr.y1+4}" text-anchor="middle" font-size="11" fill="#fff" font-weight="700">${idx+1}</text>
        <text x="${dr.x1 + 14}" y="${dr.y1 + 4}" font-size="12" font-weight="700" fill="#be123c">${dr.note}</text>`;
    }
    svg.appendChild(g);
  });
}

// Drawing tools on SVG
let dragStart = null;
function svgPoint(ev) {
  const svg = document.getElementById('arch-svg');
  const pt = svg.createSVGPoint();
  pt.x = ev.clientX; pt.y = ev.clientY;
  return pt.matrixTransform(svg.getScreenCTM().inverse());
}
document.querySelectorAll('[data-tool]').forEach(btn => {
  btn.addEventListener('click', () => {
    state.tool = btn.dataset.tool;
    document.querySelectorAll('[data-tool]').forEach(b => b.classList.toggle('active', b === btn));
    document.getElementById('canvas-hint').textContent = state.tool === 'select' ? '点击任意节点或连线即可锚定批注' : '在画布上点击或拖拽完成标注';
  });
});
document.getElementById('btn-undo-draw').addEventListener('click', () => { state.drawings.pop(); renderArch(); updateCount(); });
const svgEl = document.getElementById('arch-svg');
svgEl.addEventListener('mousedown', (ev) => {
  if (state.tool === 'box' || state.tool === 'arrow') dragStart = svgPoint(ev);
});
svgEl.addEventListener('mouseup', (ev) => {
  if (state.tool === 'pin') {
    const p = svgPoint(ev);
    openPop({ kind: 'draw', drawKind: 'pin', x1: p.x, y1: p.y, head: '图上自由便签', note: '' }, ev.clientX, ev.clientY);
    return;
  }
  if (!dragStart) return;
  const end = svgPoint(ev);
  const start = dragStart; dragStart = null;
  if (Math.hypot(end.x - start.x, end.y - start.y) < 12) return;
  openPop({ kind: 'draw', drawKind: state.tool, x1: start.x, y1: start.y, x2: end.x, y2: end.y, head: state.tool === 'box' ? '框选区域标注' : '箭头指向标注', note: '' }, ev.clientX, ev.clientY);
});

// Popover logic
const pop = document.getElementById('pop');
const popRename = document.getElementById('pop-rename');
const popNote = document.getElementById('pop-note');
const popDel = document.getElementById('pop-del');
function openPop(ctx, cx, cy) {
  state.activePop = ctx;
  document.getElementById('pop-head').textContent = ctx.head;
  popRename.style.display = ctx.kind === 'node' ? 'block' : 'none';
  popRename.value = ctx.newLabel || '';
  popNote.value = ctx.note || '';
  popDel.style.display = (ctx.kind === 'node' && state.nodeNotes[ctx.id]) || (ctx.kind === 'edge' && state.edgeNotes[ctx.id]) || (ctx.kind === 'item' && ctx.note) ? 'inline-block' : 'none';
  pop.style.left = Math.min(cx + 10, window.innerWidth - 340) + 'px';
  pop.style.top = Math.min(cy + 10, window.innerHeight - 210) + 'px';
  pop.style.display = 'block';
  popNote.focus();
}
document.getElementById('pop-cancel').addEventListener('click', () => { pop.style.display = 'none'; state.activePop = null; });
document.getElementById('pop-del').addEventListener('click', () => {
  const c = state.activePop; if (!c) return;
  if (c.kind === 'node') delete state.nodeNotes[c.id];
  if (c.kind === 'edge') delete state.edgeNotes[c.id];
  if (c.kind === 'item') state.itemEdits[c.id].note = '';
  pop.style.display = 'none'; state.activePop = null;
  renderArch(); renderItems(); updateCount();
});
document.getElementById('pop-save').addEventListener('click', () => {
  const c = state.activePop; if (!c) return;
  const note = popNote.value.trim();
  if (c.kind === 'node') {
    const nl = popRename.value.trim() || c.origLabel;
    if (note || nl !== c.origLabel) state.nodeNotes[c.id] = { origLabel: c.origLabel, newLabel: nl, note };
  } else if (c.kind === 'edge') {
    if (note) state.edgeNotes[c.id] = { note };
  } else if (c.kind === 'item') {
    state.itemEdits[c.id].note = note;
  } else if (c.kind === 'draw' && note) {
    state.drawings.push({ kind: c.drawKind, x1: c.x1, y1: c.y1, x2: c.x2, y2: c.y2, note });
  }
  pop.style.display = 'none'; state.activePop = null;
  renderArch(); renderItems(); updateCount();
});

// Export standard .excalidraw JSON
document.getElementById('btn-excalidraw').addEventListener('click', () => {
  const elements = [];
  (SPEC.diagram?.nodes || []).forEach((n, i) => {
    const w = n.w || 164, h = n.h || 62;
    elements.push({ id: 'rect-' + n.id, type: 'rectangle', x: n.x, y: n.y, width: w, height: h, strokeColor: '#1e293b', backgroundColor: '#eff6ff', fillStyle: 'solid', strokeWidth: 2, roughness: 1, roundness: { type: 3 }, seed: 100 + i, version: 1, isDeleted: false });
    elements.push({ id: 'txt-' + n.id, type: 'text', x: n.x + 12, y: n.y + 18, width: w - 24, height: 28, text: (state.nodeNotes[n.id]?.newLabel || n.label) + (n.sub ? '\n' + n.sub : ''), fontSize: 16, fontFamily: 1, textAlign: 'center', verticalAlign: 'middle', strokeColor: '#0f172a', seed: 200 + i, version: 1, isDeleted: false });
  });
  const blob = new Blob([JSON.stringify({ type: 'excalidraw', version: 2, source: 'claude-devkit', elements, appState: { viewBackgroundColor: '#ffffff' } }, null, 2)], { type: 'application/json' });
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = (SPEC.slug || 'architecture') + '.excalidraw'; a.click();
});

// Build Compact Delta Markdown
function countChanges() {
  let n = state.protoCount + state.drawings.length + Object.keys(state.nodeNotes).length + Object.keys(state.edgeNotes).length;
  if (state.goalNow !== state.goalOrig) n++;
  Object.values(state.itemEdits).forEach(e => { if (e.now !== e.orig || e.deleted || e.note) n++; });
  return n;
}
function updateCount() { document.getElementById('total-cnt').textContent = String(countChanges()); }

function buildDelta() {
  const opt = (SPEC.options || []).find(o => o.id === state.selectedOption);
  const lines = [`## 方案与原型评审裁定：${SPEC.title || ''}`];
  if (opt) lines.push(`- 拍板方案：采纳【${opt.name}】`);
  if (state.goalNow !== state.goalOrig) lines.push(`- 目标修订："${state.goalOrig}" -> "${state.goalNow}"`);

  const textDiffs = [];
  Object.entries(state.itemEdits).forEach(([id, e]) => {
    if (e.deleted) textDiffs.push(`  - [${id}] 删除「${e.orig}」`);
    else if (e.now !== e.orig) textDiffs.push(`  - [${id}] "${e.orig}" -> "${e.now}"`);
    if (e.note) textDiffs.push(`  - [${id} 批注] ${e.note}`);
  });
  if (textDiffs.length) { lines.push('- 文本与条目修订：', ...textDiffs); }

  const diagNotes = [];
  Object.entries(state.nodeNotes).forEach(([id, nn]) => {
    const rn = nn.newLabel !== nn.origLabel ? `改名 "${nn.origLabel}" -> "${nn.newLabel}"` : '';
    const nt = nn.note ? `批注：${nn.note}` : '';
    diagNotes.push(`  - [节点: ${id}] ${[rn, nt].filter(Boolean).join('；')}`);
  });
  Object.entries(state.edgeNotes).forEach(([id, en]) => diagNotes.push(`  - [连线: ${id}] ${en.note}`));
  state.drawings.forEach((d, i) => diagNotes.push(`  - [图标注 #${i+1} (${d.kind})] ${d.note}`));
  if (diagNotes.length) { lines.push('- 架构图标注：', ...diagNotes); }

  if (state.protoCount > 0 && state.protoDelta) { lines.push('', state.protoDelta); }
  if (countChanges() === 0) lines.push('- 无额外修改，直接按选定方案推进（Approve）。');
  return lines.join('\n');
}

document.getElementById('btn-export').addEventListener('click', () => {
  document.getElementById('delta-pre').textContent = buildDelta();
  document.getElementById('copy-status').textContent = '只包含你的拍板、文字 Diff 与精准节点/组件锚点';
  document.getElementById('modal-bg').style.display = 'flex';
});
document.getElementById('modal-close').addEventListener('click', () => { document.getElementById('modal-bg').style.display = 'none'; });
document.getElementById('modal-copy').addEventListener('click', () => {
  navigator.clipboard.writeText(document.getElementById('delta-pre').textContent).then(() => {
    document.getElementById('copy-status').textContent = '已复制！直接粘贴回 Claude Code 即可精准按你的 Taste 执行。';
  });
});

renderOptions(); renderItems(); renderArch(); updateCount();
</script>
</body>
</html>
"""


def _safe_json_for_script(obj) -> str:
    """Escape `</` so embedded HTML/text can never prematurely close an enclosing <script> tag."""
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def render_plan_board(spec: dict, prototype_html: str = "") -> str:
    """Render a concise plan/architecture spec JSON (plus optional interactive prototype) to single-file HTML."""
    title = html.escape(spec.get("title") or "方案评审")
    proto_injected = inject_prototype_overlay(prototype_html, title=spec.get("title") or "UI 原型") if prototype_html else ""
    out = PLAN_BOARD_TEMPLATE.replace("__TITLE__", title)
    out = out.replace("__SPEC_JSON__", _safe_json_for_script(spec))
    out = out.replace("__PROTO_HTML_JSON__", _safe_json_for_script(proto_injected))
    return out


DEMO_SPEC = {
    "slug": "order-export-plan",
    "title": "订单批量导出功能 · 技术架构与原型评审",
    "goal": "支持运营按筛选条件异步导出最多 5 万条订单 CSV，不阻塞主查询库并在完成后提供站内下载。",
    "options": [
        {
            "id": "opt-a",
            "name": "方案 A：同步流式下载",
            "summary": "API 直接流式查主库返回 CSV，实现简单但大导出会拖慢主库并易触发网关超时。",
            "effort": "低（0.5 天）",
            "gain": "快上线",
            "reversibility": "高",
            "recommended": False,
        },
        {
            "id": "opt-b",
            "name": "方案 B：异步任务 + 只读副本 + 对象存储",
            "summary": "写入导出任务后由 Worker 查只读副本生成文件上传对象存储，前端轮询状态下载。",
            "effort": "中（1.5 天）",
            "gain": "零主库冲击",
            "reversibility": "高",
            "recommended": True,
        },
    ],
    "diagram": {
        "nodes": [
            {"id": "web", "label": "订单列表页", "sub": "筛选 + 导出入口", "kind": "entry", "x": 24, "y": 150},
            {"id": "api", "label": "Export API", "sub": "鉴权 · 限流 · 建单", "kind": "core", "x": 290, "y": 150},
            {"id": "queue", "label": "任务队列", "sub": "幂等键防重", "kind": "gate", "x": 556, "y": 54},
            {"id": "worker", "label": "Export Worker", "sub": "分片流式写 CSV", "kind": "worker", "x": 822, "y": 54},
            {"id": "replica", "label": "只读副本 DB", "sub": "隔离主库读压力", "kind": "store", "x": 822, "y": 244},
            {"id": "oss", "label": "对象存储", "sub": "临时签名链接 24h", "kind": "store", "x": 556, "y": 244},
        ],
        "edges": [
            {"id": "e1", "from": "web", "to": "api", "label": "POST /exports"},
            {"id": "e2", "from": "api", "to": "queue", "label": "入队"},
            {"id": "e3", "from": "queue", "to": "worker", "label": "消费"},
            {"id": "e4", "from": "worker", "to": "replica", "label": "分页只读", "dashed": True},
            {"id": "e5", "from": "worker", "to": "oss", "label": "上传 CSV"},
            {"id": "e6", "from": "oss", "to": "api", "label": "签名下载 URL", "dashed": True},
        ],
    },
    "items": [
        {"id": "AC-1", "text": "单次导出上限 50,000 条，超限时前端内联提示缩小时间范围。"},
        {"id": "AC-2", "text": "同一用户 60 秒内相同筛选条件复用已有任务，防重复提交。"},
        {"id": "AC-3", "text": "导出文件仅创建者本人可下载，签名链接 24 小时后自动失效。"},
        {"id": "Task-1", "text": "新建 export_jobs 表与 /api/orders/exports 创建及状态查询接口。"},
        {"id": "Task-2", "text": "实现流式分片 Worker（每批 2000 条）与脱敏字段处理。"},
        {"id": "Task-3", "text": "前端增加导出按钮、进度抽屉（含空态/失败重试）与 Playwright E2E。"},
    ],
}

DEMO_PROTOTYPE_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<style>
  body { margin: 0; padding: 66px 24px 24px; background: #f8fafc; color: #0f172a; font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Microsoft YaHei UI", sans-serif; }
  .shell { max-width: 960px; margin: 0 auto; background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 20px 24px; box-shadow: 0 4px 16px rgba(15,23,42,0.04); }
  .head { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 16px; }
  .head h2 { margin: 0; font-size: 18px; }
  .filters { display: flex; flex-wrap: wrap; gap: 10px; padding: 12px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 10px; margin-bottom: 16px; }
  .filters input, .filters select { padding: 7px 10px; border: 1px solid #cbd5e1; border-radius: 7px; font-size: 13px; background: #fff; }
  .btn { padding: 7px 14px; border-radius: 8px; border: 1px solid #cbd5e1; background: #fff; font-weight: 600; cursor: pointer; font-size: 13px; }
  .btn-primary { background: #2563eb; border-color: #2563eb; color: #fff; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { text-align: left; padding: 10px 12px; border-bottom: 1px solid #e2e8f0; }
  th { color: #64748b; font-weight: 600; background: #f8fafc; }
  .status { display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11.5px; font-weight: 600; background: #ecfdf5; color: #047857; }
  .drawer { margin-top: 16px; padding: 12px 16px; border-radius: 10px; background: #eff6ff; border: 1px solid #bfdbfe; display: flex; justify-content: space-between; align-items: center; }
</style>
</head>
<body>
  <div class="shell" data-slot="order-page">
    <div class="head" data-slot="page-header">
      <div>
        <h2>订单管理</h2>
        <div style="font-size:12.5px;color:#64748b;">共 12,480 条记录 · 支持按当前筛选条件异步导出 CSV</div>
      </div>
      <div style="display:flex;gap:8px;">
        <button class="btn" data-slot="export-history-btn">导出记录 (2)</button>
        <button class="btn btn-primary" data-slot="export-primary-btn" onclick="document.getElementById('export-toast').style.display='flex'">导出当前筛选</button>
      </div>
    </div>
    <div class="filters" data-slot="filter-bar">
      <input type="text" placeholder="搜索订单号 / 客户名" />
      <select><option>全部状态</option><option>已支付</option><option>待发货</option></select>
      <select><option>最近 30 天</option><option>最近 7 天</option></select>
      <button class="btn" data-slot="reset-filter-btn">重置</button>
    </div>
    <table data-slot="order-table">
      <thead><tr><th>订单号</th><th>客户</th><th>金额</th><th>状态</th><th>创建时间</th></tr></thead>
      <tbody>
        <tr><td>ORD-20261130-001</td><td>示例企业 A</td><td style="font-variant-numeric:tabular-nums">¥ 12,800.00</td><td><span class="status">已支付</span></td><td>2026-11-30 09:12</td></tr>
        <tr><td>ORD-20261130-002</td><td>示例企业 B</td><td style="font-variant-numeric:tabular-nums">¥ 4,560.00</td><td><span class="status">已支付</span></td><td>2026-11-30 08:45</td></tr>
      </tbody>
    </table>
    <div class="drawer" id="export-toast" data-slot="export-progress-banner">
      <span>正在后台生成 CSV（已处理 68% · 约剩余 8 秒）</span>
      <button class="btn" data-slot="cancel-export-btn" onclick="this.parentElement.style.display='none'">取消导出</button>
    </div>
  </div>
</body>
</html>
"""


def main(argv=None):
    parser = argparse.ArgumentParser(description="Claude DevKit HTML Review Workbench Generator")
    sub = parser.add_subparsers(dest="mode", required=True)

    p_plan = sub.add_parser("plan", help="Render plan/architecture JSON (+ optional prototype HTML) to review HTML")
    p_plan.add_argument("spec", help="Path to concise plan JSON file")
    p_plan.add_argument("--prototype", default="", help="Optional HTML prototype file to embed in Tab 2")
    p_plan.add_argument("-o", "--output", required=True, help="Output single-file HTML path")
    p_plan.add_argument("--open", action="store_true", help="Open in default browser after writing")

    p_proto = sub.add_parser("prototype", help="Inject annotation overlay into an existing HTML prototype")
    p_proto.add_argument("html", help="Path to existing prototype HTML file")
    p_proto.add_argument("--title", default="UI 原型", help="Prototype title shown in Delta export")
    p_proto.add_argument("-o", "--output", required=True, help="Output annotated HTML path")
    p_proto.add_argument("--open", action="store_true", help="Open in default browser after writing")

    p_demo = sub.add_parser("demo", help="Generate a dual-tab Architecture + Prototype interactive demo HTML")
    p_demo.add_argument("-o", "--output", required=True, help="Output demo HTML path")
    p_demo.add_argument("--open", action="store_true", help="Open in default browser after writing")

    args = parser.parse_args(argv)
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if args.mode == "plan":
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
        proto = Path(args.prototype).read_text(encoding="utf-8") if args.prototype else ""
        content = render_plan_board(spec, proto)
    elif args.mode == "prototype":
        src = Path(args.html).read_text(encoding="utf-8")
        content = inject_prototype_overlay(src, title=args.title)
    else:
        content = render_plan_board(DEMO_SPEC, DEMO_PROTOTYPE_HTML)

    out_path.write_text(content, encoding="utf-8")
    print(str(out_path.resolve()))
    if args.open:
        webbrowser.open(out_path.resolve().as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
