import React from "react";
import "../styles/photo-hero.css";

/* Full-width photo with its title on it. A `text` line passed in is not shown: the title says it. */
export function PhotoHero({ img, title, children, size = "md", pos = "center" }) {
  return (
    <section className={`ph ph-${size}`}>
      <img src={img} alt="" className="ph-img" style={{ objectPosition: pos }} fetchpriority="high" />
      <div className="ph-shade" />
      <div className="ph-in">
        <h1>{title}</h1>
        {children && <div className="ph-actions">{children}</div>}
      </div>
    </section>
  );
}
