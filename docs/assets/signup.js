/* Christian Curator inline Daily Digest signup (edition, voice and topic pages).

   Wires every form.cc-inline-signup-form, the block frontend/site_skin.py
   inline_signup_html() writes between the CC-INLINE-SIGNUP markers. Same
   Cloudflare Worker, reCAPTCHA v3 key, honeypot and JSON fields as the
   homepage form (frontend/template.html) and the topic top block
   (docs/assets/topic.js). reCAPTCHA loads on first focus of the form or on
   submit, never at startup. No popup, no cookies, no tracking parameters.
   GA4 event: signup {method: 'email', source}.

   After editing this file run scripts/apply_site_skin.py --apply so the ?v=
   hash on every page moves. */
(function () {
  'use strict';
  var doc = document;
  var forms = doc.querySelectorAll('form.cc-inline-signup-form');
  if (!forms.length) return;

  var WORKER_URL = 'https://orange-bird-0b93.tdaly678.workers.dev/';
  var SITE_KEY = '6LfNEL4sAAAAAMOuBd1AqaSaL6GLd9WnkOXSjkMV';
  var loaded = false;
  function loadCaptcha() {
    if (loaded) return;
    loaded = true;
    var s = doc.createElement('script');
    s.src = 'https://www.google.com/recaptcha/api.js?render=' + SITE_KEY;
    s.async = true;
    doc.head.appendChild(s);
  }

  function wire(form) {
    var box = form.parentNode;
    var msg = box.querySelector('.cc-inline-signup-msg');
    var submit = form.querySelector('button[type=submit]');
    var label = submit.textContent;
    function say(text, ok) {
      msg.textContent = text;
      msg.className = 'cc-inline-signup-msg ' + (ok ? 'is-ok' : 'is-err');
    }
    function reset() {
      submit.disabled = false;
      submit.textContent = label;
    }
    form.addEventListener('focusin', loadCaptcha);
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var email = (form.email.value || '').trim();
      var source = (form.source && form.source.value) || 'inline';
      if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) { say('Please enter a valid email address.'); return; }
      say('', true);
      submit.disabled = true;
      submit.textContent = 'Subscribing…';
      loadCaptcha();
      var tries = 0;
      (function go() {
        if (typeof grecaptcha === 'undefined' || !grecaptcha.ready) {
          if (++tries > 50) { say('Verification is still loading. Please try again in a moment.'); reset(); return; }
          return setTimeout(go, 200);
        }
        grecaptcha.ready(function () {
          grecaptcha.execute(SITE_KEY, { action: 'subscribe' }).then(function (token) {
            return fetch(WORKER_URL, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ email: email, token: token, honeypot: form.honeypot.value || '', source: source })
            });
          }).then(function (resp) {
            return resp.json().then(function (data) { return { ok: resp.ok, data: data }; });
          }).then(function (res) {
            if (res.ok && res.data && res.data.success) {
              form.style.display = 'none';
              say(res.data.alreadySubscribed ? 'You are already subscribed. Thank you.'
                : 'You are subscribed. Check your inbox for a confirmation email.', true);
              if (typeof gtag === 'function') gtag('event', 'signup', { method: 'email', source: source });
            } else {
              say((res.data && res.data.error) || 'Signup failed. Please try again.');
              reset();
            }
          }).catch(function () { say('Network error. Please try again.'); reset(); });
        });
      })();
    });
  }

  for (var i = 0; i < forms.length; i++) wire(forms[i]);
})();
