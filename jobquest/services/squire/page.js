// JobQuest Squire: runs inside an application page. Finds the form's questions, marks what it
// filled, and tells JobQuest what the user typed when they submit (so it can remember answers).
(() => {
  if (window.__jq) return;
  let counter = 0;
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const visible = (el) => {
    if (!el || el.disabled) return false;
    const style = getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none') return false;
    return el.getClientRects().length > 0;
  };
  const textOf = (el) => norm(el ? el.innerText || el.textContent : '');

  function byIds(ids) {
    return norm((ids || '').split(/\s+/).map((id) => textOf(document.getElementById(id))).join(' '));
  }

  // The question text for a control, trying the accessible name first and then nearby text.
  function labelFor(el) {
    if (el.getAttribute('aria-labelledby')) {
      const t = byIds(el.getAttribute('aria-labelledby'));
      if (t) return t;
    }
    if (el.id) {
      const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (l && textOf(l)) return textOf(l);
    }
    const wrap = el.closest('label');
    if (wrap && textOf(wrap)) return textOf(wrap);
    if (el.getAttribute('aria-label')) return norm(el.getAttribute('aria-label'));
    let node = el;
    for (let depth = 0; depth < 4 && node; depth++) {
      node = node.parentElement;
      if (!node) break;
      const cand = node.querySelector('label, legend, [class*="label" i], [class*="question" i], [class*="title" i]');
      if (cand && !cand.contains(el) && textOf(cand) && textOf(cand).length < 300) return textOf(cand);
    }
    return norm(el.getAttribute('placeholder') || el.name || '');
  }

  function groupLabel(inputs) {
    const fs = inputs[0].closest('fieldset');
    if (fs) {
      const lg = fs.querySelector('legend');
      if (lg && textOf(lg)) return textOf(lg);
    }
    const group = inputs[0].closest('[role="radiogroup"], [role="group"]');
    if (group) {
      const t = group.getAttribute('aria-labelledby') ? byIds(group.getAttribute('aria-labelledby')) : norm(group.getAttribute('aria-label'));
      if (t) return t;
    }
    // Walk up until the container holds every option, then take the text before the first option.
    let node = inputs[0].parentElement;
    while (node && !inputs.every((i) => node.contains(i))) node = node.parentElement;
    for (let depth = 0; depth < 3 && node; depth++, node = node.parentElement) {
      const cand = node.querySelector('label:not(:has(input)), legend, [class*="label" i], [class*="question" i]');
      if (cand && !inputs.some((i) => cand.contains(i)) && textOf(cand)) return textOf(cand);
    }
    return norm(inputs[0].name);
  }

  function optionLabel(input) {
    if (input.id) {
      const l = document.querySelector(`label[for="${CSS.escape(input.id)}"]`);
      if (l) return textOf(l);
    }
    const wrap = input.closest('label');
    if (wrap) return textOf(wrap);
    return norm(input.getAttribute('aria-label') || input.value);
  }

  // Upload buttons are often labelled just "Attach": name the field from its id or its section instead.
  const WEAK_LABEL = /^(attach|upload|browse|choose( a)? files?|select( a)? files?|drop (your )?files?( here)?|add( a)? files?|or)$/i;
  function fileLabel(el) {
    const hint = (el.name || el.id || '').replace(/[_-]+/g, ' ').trim();
    let node = el.parentElement;
    for (let depth = 0; depth < 5 && node; depth++, node = node.parentElement) {
      const cand = node.querySelector('[id*="label" i], [class*="label" i], legend, h3, h4');
      if (cand && !cand.contains(el) && textOf(cand) && !WEAK_LABEL.test(textOf(cand))) return textOf(cand);
    }
    return hint ? hint.charAt(0).toUpperCase() + hint.slice(1) : '';
  }

  function isRequired(el, label) {
    return !!(el.required || el.getAttribute('aria-required') === 'true' || /\*\s*$|✱|\(required\)/i.test(label || ''));
  }

  function tag(el) {
    if (!el.dataset.jq) el.dataset.jq = `f${++counter}`;
    return el.dataset.jq;
  }

  function scan() {
    const fields = [];
    const seenGroups = new Set();
    const controls = document.querySelectorAll('input, textarea, select, [role="combobox"], button[aria-haspopup="listbox"]');
    for (const el of controls) {
      const type = (el.getAttribute('type') || el.tagName).toLowerCase();
      if (['hidden', 'submit', 'button', 'reset', 'image', 'search', 'password'].includes(type)) continue;
      if (el.closest('[data-jq-ui]')) continue;
      if (type !== 'file' && !visible(el)) continue;
      // Helper inputs some widgets add for validation (react-select's hidden "required" input).
      if (type !== 'file' && el.getAttribute('aria-hidden') === 'true' && el.tabIndex === -1) continue;
      if (type !== 'file' && getComputedStyle(el).opacity === '0' && el.tabIndex === -1) continue;
      if (type === 'radio' || type === 'checkbox') {
        const name = el.name;
        const group = name ? [...document.querySelectorAll(`input[type="${type}"][name="${CSS.escape(name)}"]`)].filter(visible) : [el];
        if (name && seenGroups.has(type + name)) continue;
        if (name) seenGroups.add(type + name);
        if (type === 'checkbox' && group.length === 1) {
          const label = optionLabel(el) || labelFor(el);
          fields.push({ id: tag(el), kind: 'checkbox', label, required: isRequired(el, label), checked: el.checked, name });
          continue;
        }
        const label = groupLabel(group);
        const id = tag(group[0]);
        group.forEach((g) => (g.dataset.jqGroup = id));
        fields.push({
          id,
          kind: type === 'radio' ? 'radio' : 'checkboxgroup',
          label,
          required: group.some((g) => isRequired(g, label)) || /\*\s*$/.test(label),
          options: group.map(optionLabel),
          value: group.filter((g) => g.checked).map(optionLabel).join(', '),
          name,
        });
        continue;
      }
      if (el.tagName === 'INPUT' && el.getAttribute('role') === 'combobox' && el.closest('[data-jq-skip]')) continue;
      let label = labelFor(el);
      if (WEAK_LABEL.test(label)) label = fileLabel(el) || label;
      const field = { id: tag(el), label, required: isRequired(el, label), name: el.name || el.id || '' };
      if (el.tagName === 'SELECT') {
        field.kind = 'select';
        field.options = [...el.options].map((o) => norm(o.textContent)).filter((t) => t && !/^(select|choose|please select|--)/i.test(t));
        field.value = el.selectedIndex > 0 ? norm(el.options[el.selectedIndex].textContent) : '';
      } else if (el.getAttribute('role') === 'combobox' || el.getAttribute('aria-haspopup') === 'listbox') {
        field.kind = 'combobox';
        field.value = norm(el.value || el.innerText);
      } else if (el.tagName === 'TEXTAREA') {
        field.kind = 'textarea';
        field.value = el.value;
      } else {
        field.kind = ['email', 'tel', 'number', 'date', 'url', 'file'].includes(type) ? type : 'text';
        field.value = type === 'file' ? (el.files && el.files.length ? el.files[0].name : '') : el.value;
        if (type === 'file') field.accept = el.getAttribute('accept') || '';
      }
      fields.push(field);
    }
    return fields;
  }

  const COLORS = { missing: '#f5a524', drafted: '#5b8def', filled: '#3fb27f' };
  function mark(id, state, note) {
    const el = document.querySelector(`[data-jq="${id}"]`);
    if (!el) return;
    const target = el.type === 'file' ? el.parentElement || el : el;
    target.style.outline = `3px solid ${COLORS[state] || '#888'}`;
    target.style.outlineOffset = '2px';
    target.dataset.jqState = state;
    if (note) target.title = note;
  }

  function banner(html, tone) {
    let box = document.getElementById('jq-banner');
    if (!box) {
      box = document.createElement('div');
      box.id = 'jq-banner';
      box.dataset.jqUi = '1';
      box.style.cssText = 'position:fixed;z-index:2147483647;right:16px;bottom:16px;max-width:380px;padding:14px 16px;border-radius:14px;font:14px/1.45 system-ui,sans-serif;color:#f4f0ff;box-shadow:0 10px 30px rgba(0,0,0,.35);background:#241b3d;border:2px solid #f0c75e';
      document.documentElement.appendChild(box);
    }
    box.style.borderColor = tone === 'warn' ? '#f5a524' : tone === 'ok' ? '#3fb27f' : '#f0c75e';
    box.innerHTML = html;
  }

  function values() {
    const out = {};
    document.querySelectorAll('[data-jq]').forEach((el) => {
      const id = el.dataset.jq;
      if (el.type === 'radio' || (el.type === 'checkbox' && el.dataset.jqGroup)) {
        const group = document.querySelectorAll(`[data-jq-group="${id}"]`);
        out[id] = [...group].filter((g) => g.checked).map(optionLabel).join(', ');
      } else if (el.type === 'checkbox') out[id] = el.checked ? 'yes' : 'no';
      else if (el.tagName === 'SELECT') out[id] = el.selectedIndex >= 0 ? norm(el.options[el.selectedIndex].textContent) : '';
      else if (el.type === 'file') out[id] = el.files && el.files.length ? el.files[0].name : '';
      else out[id] = norm(el.value || (el.getAttribute('role') === 'combobox' ? el.innerText : ''));
    });
    return out;
  }

  // When the user submits, hand JobQuest the final answers (it learns the ones it didn't know).
  function report(reason) {
    if (typeof window.jqCapture === 'function') {
      try {
        window.jqCapture({ reason, values: values(), url: location.href });
      } catch (e) {
        /* JobQuest closed */
      }
    }
  }
  document.addEventListener('submit', () => report('submit'), true);
  document.addEventListener(
    'click',
    (e) => {
      const b = e.target.closest('button, input[type="submit"], [role="button"]');
      if (b && /submit|apply|send application|finish/i.test(norm(b.innerText || b.value || b.getAttribute('aria-label')))) report('click');
    },
    true,
  );

  window.__jq = { scan, mark, banner, values, report };
})();
