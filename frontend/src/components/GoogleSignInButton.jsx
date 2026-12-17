import React, { useEffect, useRef, useState } from "react";
import { useI18n } from "../context/I18nContext";

const GOOGLE_CLIENT_ID = import.meta.env.VITE_GOOGLE_CLIENT_ID || "";

export function GoogleSignInButton({ onCredential, onError, disabled = false }) {
  const { t } = useI18n();
  const btnRef = useRef(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!GOOGLE_CLIENT_ID || !btnRef.current) return;

    let cancelled = false;
    const initGsi = () => {
      if (cancelled || !window.google?.accounts?.id || !btnRef.current) return false;
      window.google.accounts.id.initialize({
        client_id: GOOGLE_CLIENT_ID,
        callback: (res) => {
          if (res?.credential) onCredential(res.credential);
          else onError?.("Google sign-in did not return a credential.");
        },
      });
      btnRef.current.replaceChildren();
      window.google.accounts.id.renderButton(btnRef.current, {
        theme: "outline",
        size: "large",
        width: btnRef.current.offsetWidth || 320,
        text: "continue_with",
        shape: "rectangular",
      });
      setReady(true);
      return true;
    };

    if (!initGsi()) {
      const id = setInterval(() => {
        if (initGsi()) clearInterval(id);
      }, 250);
      return () => {
        cancelled = true;
        clearInterval(id);
      };
    }
    return () => { cancelled = true; };
  }, [onCredential, onError]);

  if (!GOOGLE_CLIENT_ID) {
    return (
      <button
        type="button"
        className="btn-alt"
        disabled
        title="Set VITE_GOOGLE_CLIENT_ID to enable Google Sign-In"
        style={{ width: "100%", opacity: 0.65, display: "flex", alignItems: "center", justifyContent: "center", gap: 8 }}
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12.48 10.92v3.28h7.84c-.24 1.84-.853 3.187-1.787 4.133-1.147 1.147-2.933 2.4-6.053 2.4-4.827 0-8.6-3.893-8.6-8.72s3.773-8.72 8.6-8.72c2.6 0 4.507 1.027 5.907 2.347l2.307-2.307C18.747 1.44 16.133 0 12.48 0 5.867 0 .307 5.387.307 12s5.56 12 12.173 12c3.573 0 6.267-1.173 8.373-3.36 2.16-2.16 2.84-5.213 2.84-7.667 0-.76-.053-1.467-.173-2.053H12.48z" /></svg>
        <span>{t("auth.google_btn")}</span>
      </button>
    );
  }

  return (
    <div style={{ width: "100%", opacity: disabled ? 0.5 : 1, pointerEvents: disabled ? "none" : "auto" }}>
      <div ref={btnRef} style={{ width: "100%", minHeight: ready ? 40 : 0 }} />
    </div>
  );
}

