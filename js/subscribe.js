// Inline newsletter signup → Mailchimp "General List" (audience 6d88944e7d).
// Posts through Mailchimp's JSONP endpoint so the visitor never leaves the page.
// Without JavaScript the form still works: it posts to the regular hosted endpoint.
(function () {
  // Mailchimp retired /subscribe/post-json (404); /subscribe/post answers JSONP when given c=.
  const ENDPOINT = 'https://cru.us7.list-manage.com/subscribe/post';
  const U = '4fe5bace086fac1b7d2576725';
  const LIST = '6d88944e7d';
  // Value written to the hidden "Аудитории" field (MERGE6) for every website signup.
  // Leave empty to keep the field blank.
  const AUDIENCE_VALUE = 'EN';
  const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;

  function jsonp(params) {
    return new Promise((resolve, reject) => {
      const cb = 'mcCb' + Date.now() + Math.floor(Math.random() * 1000);
      const s = document.createElement('script');
      const timer = setTimeout(() => { cleanup(); reject(new Error('timeout')); }, 15000);
      function cleanup() { clearTimeout(timer); delete window[cb]; s.remove(); }
      window[cb] = (data) => { cleanup(); resolve(data); };
      s.onerror = () => { cleanup(); reject(new Error('network')); };
      s.src = ENDPOINT + '?' + new URLSearchParams({ ...params, c: cb }).toString();
      document.head.appendChild(s);
    });
  }

  function setStatus(form, kind, text) {
    const el = form.querySelector('.nl-form-status');
    el.textContent = text;
    el.dataset.kind = kind;
    el.hidden = !text;
  }

  document.querySelectorAll('form.nl-form').forEach((form) => {
    form.setAttribute('novalidate', '');
    form.addEventListener('submit', async (ev) => {
      ev.preventDefault();
      const email = form.querySelector('[name="MERGE0"]');
      const fname = form.querySelector('[name="MERGE1"]');
      const lname = form.querySelector('[name="MERGE2"]');
      const trap = form.querySelector('.nl-form-trap input');
      const btn = form.querySelector('button[type="submit"]');

      if (trap && trap.value) return; // bot
      const addr = email.value.trim();
      if (!EMAIL_RE.test(addr)) {
        email.setAttribute('aria-invalid', 'true');
        setStatus(form, 'error', 'Please enter a valid email address.');
        email.focus();
        return;
      }
      email.removeAttribute('aria-invalid');

      const params = { u: U, id: LIST, MERGE0: addr };
      if (fname && fname.value.trim()) params.MERGE1 = fname.value.trim();
      if (lname && lname.value.trim()) params.MERGE2 = lname.value.trim();
      if (AUDIENCE_VALUE) params.MERGE6 = AUDIENCE_VALUE;
      params['b_' + U + '_' + LIST] = '';

      btn.disabled = true;
      const label = btn.textContent;
      btn.textContent = 'Sending…';
      setStatus(form, '', '');
      try {
        const res = await jsonp(params);
        const msg = String(res && res.msg || '');
        if (res && res.result === 'success') {
          form.classList.add('is-done');
          setStatus(form, 'ok', 'Thank you. You’re subscribed, and our next update will come to your inbox.');
          if (window.gtag) window.gtag('event', 'subscribe_submit', { event_category: 'engagement', event_label: form.dataset.source || 'site' });
        } else if (/already subscribed/i.test(msg)) {
          setStatus(form, 'ok', 'You are already on our list. Thank you for following along.');
        } else if (/too many/i.test(msg)) {
          setStatus(form, 'error', 'Too many attempts with this address. Please try again later.');
        } else {
          setStatus(form, 'error', 'We couldn’t subscribe this address. Please check it and try again.');
        }
      } catch (e) {
        setStatus(form, 'error', 'Connection failed. Please try again.');
      } finally {
        btn.disabled = false;
        btn.textContent = label;
      }
    });
  });
})();
