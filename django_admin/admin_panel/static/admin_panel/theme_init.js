// Default to dark theme on first visit while keeping Unfold's Light/Dark/System switcher active,
// and switch admin RU/EN language in-place without a page reload.
(function () {
  try {
    if (!localStorage.getItem('_x_adminTheme')) {
      localStorage.setItem('_x_adminTheme', JSON.stringify('dark'));
      document.documentElement.classList.add('dark');
    }
  } catch (e) {}

  function updateThemeButtonLabel(btn) {
    if (!btn) return;
    const isDark = document.documentElement.classList.contains('dark');
    const isEn = (document.documentElement.lang || 'ru').toLowerCase().startsWith('en');
    const lightLabel = isEn ? 'Light theme' : 'Светлая тема';
    const darkLabel = isEn ? 'Dark theme' : 'Тёмная тема';
    btn.innerHTML = isDark
      ? `<span class="material-symbols-outlined" style="font-size:18px;">light_mode</span><span>${lightLabel}</span>`
      : `<span class="material-symbols-outlined" style="font-size:18px;">dark_mode</span><span>${darkLabel}</span>`;
  }

  function isSkippedNode(node) {
    if (node.nodeType !== Node.ELEMENT_NODE) return false;
    const tag = node.tagName;
    if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'IFRAME') return true;
    if (node.id === 'merts-theme-toggle') return true;
    if (node.classList && node.classList.contains('select2-container')) return true;
    return false;
  }

  function isSafeInlineLeaf(el) {
    if (el.hasAttribute('x-data')) return false;
    return !el.querySelector('input, select, textarea, form, button, [x-data]');
  }

  function syncAttributes(liveEl, nextEl) {
    for (const attr of ['placeholder', 'title', 'aria-label', 'alt']) {
      if (nextEl.hasAttribute(attr)) {
        const val = nextEl.getAttribute(attr);
        if (liveEl.getAttribute(attr) !== val) liveEl.setAttribute(attr, val);
      } else if (liveEl.hasAttribute(attr)) {
        liveEl.removeAttribute(attr);
      }
    }

    if (liveEl.tagName === 'INPUT') {
      const type = (liveEl.getAttribute('type') || 'text').toLowerCase();
      if (type === 'submit' || type === 'button' || type === 'reset') {
        if (nextEl.hasAttribute('value')) liveEl.value = nextEl.getAttribute('value');
      } else if (liveEl.name === 'csrfmiddlewaretoken' && nextEl.value) {
        liveEl.value = nextEl.value;
      }
    }

    if (liveEl.tagName === 'OPTGROUP' && nextEl.hasAttribute('label')) {
      liveEl.setAttribute('label', nextEl.getAttribute('label'));
    }

    if (
      (liveEl.classList && liveEl.classList.contains('merts-lang-btn')) ||
      (liveEl.tagName === 'BUTTON' && liveEl.closest('form[action$="/i18n/setlang/"]'))
    ) {
      liveEl.className = nextEl.className;
    }
  }

  function syncSelect2Display(selectEl) {
    const nextSibling = selectEl.nextElementSibling;
    if (!nextSibling || !nextSibling.classList.contains('select2-container')) return;
    const rendered = nextSibling.querySelector('.select2-selection__rendered');
    const selectedOpt = selectEl.options && selectEl.options[selectEl.selectedIndex];
    if (rendered && selectedOpt && !rendered.querySelector('li')) {
      rendered.textContent = selectedOpt.textContent;
      rendered.setAttribute('title', selectedOpt.textContent);
    }
  }

  function syncSubtree(liveEl, nextEl) {
    if (!liveEl || !nextEl) return;
    syncAttributes(liveEl, nextEl);
    if (liveEl.tagName === 'TEXTAREA') return;

    const liveTexts = [];
    const nextTexts = [];
    const liveChildren = [];
    const nextChildren = [];

    for (const n of liveEl.childNodes) {
      if (n.nodeType === Node.TEXT_NODE) {
        if (n.nodeValue.trim() !== '') liveTexts.push(n);
      } else if (n.nodeType === Node.ELEMENT_NODE && !isSkippedNode(n)) {
        liveChildren.push(n);
      }
    }
    for (const n of nextEl.childNodes) {
      if (n.nodeType === Node.TEXT_NODE) {
        if (n.nodeValue.trim() !== '') nextTexts.push(n);
      } else if (n.nodeType === Node.ELEMENT_NODE && !isSkippedNode(n)) {
        nextChildren.push(n);
      }
    }

    if (liveTexts.length === nextTexts.length) {
      for (let i = 0; i < liveTexts.length; i++) {
        if (liveTexts[i].nodeValue !== nextTexts[i].nodeValue) {
          liveTexts[i].nodeValue = nextTexts[i].nodeValue;
        }
      }
    } else if (isSafeInlineLeaf(liveEl) && isSafeInlineLeaf(nextEl)) {
      liveEl.replaceChildren(...Array.from(nextEl.childNodes, (n) => document.importNode(n, true)));
      return;
    }

    let li = 0;
    let ni = 0;
    while (li < liveChildren.length && ni < nextChildren.length) {
      const lChild = liveChildren[li];
      const nChild = nextChildren[ni];
      if (lChild.tagName === nChild.tagName) {
        syncSubtree(lChild, nChild);
        if (lChild.tagName === 'SELECT') syncSelect2Display(lChild);
        li++;
        ni++;
      } else {
        // Look ahead briefly to realign if a client-only element was injected
        let matched = false;
        for (let k = 1; k <= 3 && li + k < liveChildren.length; k++) {
          if (liveChildren[li + k].tagName === nChild.tagName) {
            li += k;
            matched = true;
            break;
          }
        }
        if (!matched) {
          for (let k = 1; k <= 3 && ni + k < nextChildren.length; k++) {
            if (lChild.tagName === nextChildren[ni + k].tagName) {
              ni += k;
              matched = true;
              break;
            }
          }
        }
        if (!matched) {
          li++;
          ni++;
        }
      }
    }
  }

  let isSwitchingLanguage = false;

  document.addEventListener('submit', async function (event) {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || !form.matches('form[action$="/i18n/setlang/"]')) {
      return;
    }
    if (event.defaultPrevented) return;

    const langInput = form.querySelector('input[name="language"]');
    const targetLang = (langInput ? langInput.value : '').trim().toLowerCase();
    const currentLang = (document.documentElement.lang || 'ru').trim().toLowerCase().slice(0, 2);

    event.preventDefault();
    if (!targetLang || targetLang === currentLang || isSwitchingLanguage) {
      return;
    }

    isSwitchingLanguage = true;
    const switchers = document.querySelectorAll('.merts-lang-switch');
    switchers.forEach((el) => el.setAttribute('aria-busy', 'true'));

    try {
      const formData = new FormData(form);
      formData.set('next', window.location.pathname + window.location.search);

      const resp = await fetch(form.action, {
        method: 'POST',
        body: formData,
        credentials: 'same-origin',
        redirect: 'follow',
        headers: { 'X-Requested-With': 'XMLHttpRequest' },
      });

      const contentType = (resp.headers.get('content-type') || '').toLowerCase();
      const finalUrl = new URL(resp.url || window.location.href, window.location.origin);
      if (!resp.ok || !contentType.includes('text/html') || finalUrl.pathname !== window.location.pathname) {
        window.location.assign(finalUrl.href);
        return;
      }

      const html = await resp.text();
      const nextDoc = new DOMParser().parseFromString(html, 'text/html');
      document.documentElement.lang = nextDoc.documentElement.lang || targetLang;
      if (nextDoc.title) document.title = nextDoc.title;

      syncSubtree(document.body, nextDoc.body);
      updateThemeButtonLabel(document.getElementById('merts-theme-toggle'));
    } catch (e) {
      form.submit();
    } finally {
      isSwitchingLanguage = false;
      switchers.forEach((el) => el.removeAttribute('aria-busy'));
    }
  });

  document.addEventListener('DOMContentLoaded', function () {
    // Inject a visible quick theme toggle button right into the top header bar
    const headerRight = document.querySelector('#header-inner .ml-auto, #header .ms-auto');
    if (headerRight && !document.getElementById('merts-theme-toggle')) {
      const btn = document.createElement('button');
      btn.id = 'merts-theme-toggle';
      btn.type = 'button';
      btn.className = 'merts-quick-theme-btn';

      updateThemeButtonLabel(btn);

      btn.addEventListener('click', function () {
        const isDark = document.documentElement.classList.contains('dark');
        const nextTheme = isDark ? 'light' : 'dark';
        localStorage.setItem('_x_adminTheme', JSON.stringify(nextTheme));
        if (nextTheme === 'dark') {
          document.documentElement.classList.add('dark');
          document.documentElement.classList.remove('light');
        } else {
          document.documentElement.classList.remove('dark');
          document.documentElement.classList.add('light');
        }
        updateThemeButtonLabel(btn);
      });

      headerRight.prepend(btn);
    }
  });
})();
