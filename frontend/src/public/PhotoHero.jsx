import React from "react";
import "../styles/photo-hero.css";

/* Full-width photo with short text on it. Keep title to one line of thought, text to one sentence. */
export function PhotoHero({ img, title, text, children, size = "md", pos = "center" }) {
  return (
    <section className={`ph ph-${size}`}>
      <img src={img} alt="" className="ph-img" style={{ objectPosition: pos }} fetchpriority="high" />
      <div className="ph-shade" />
      <div className="ph-in">
        <h1>{title}</h1>
        {text && <p>{text}</p>}
        {children && <div className="ph-actions">{children}</div>}
      </div>
    </section>
  );
}
