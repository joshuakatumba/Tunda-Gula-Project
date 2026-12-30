import { Bx, TabIcon } from "./Bx";
import React, { useState } from "react";
import { MoreSheet } from "./MoreSheet";
import { useI18n } from "../context/I18nContext";

/**
 * The phone bottom bar, the same everywhere: four tabs, then More.
 * More lists `moreTabs`, or `sections` ({ id, label, tone, tabs }) with a colored heading each.
 */
export const BottomNav = ({ tabs, moreTabs, sections, activeId, onChange }) => {
  const { t } = useI18n();
  const [showMore, setShowMore] = useState(false);
  const extra = sections ? sections.flatMap((s) => s.tabs) : moreTabs || [];
  const isMoreActive = extra.some((tab) => tab.id === activeId);

  return (
    <>
      <nav className="bottom-nav" aria-label={t("site.nav")}>
        {tabs.map((tab) => {
          const isActive = activeId === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              className={`bottom-nav-item ${isActive ? "active" : ""}`}
              onClick={() => onChange(tab.id)}
              aria-label={tab.label}
            >
              <TabIcon icon={tab.icon} />
              <span>{tab.label}</span>
            </button>
          );
        })}
        {extra.length > 0 && (
          <button
            type="button"
            className={`bottom-nav-item ${isMoreActive ? "active" : ""}`}
            onClick={() => setShowMore(true)}
            aria-label={t("nav.more")}
          >
            <Bx name="bx-grid-alt" />
            <span>{t("nav.more")}</span>
          </button>
        )}
      </nav>
      {showMore && (
        <MoreSheet
          tabs={moreTabs}
          sections={sections}
          activeId={activeId}
          onChange={onChange}
          onClose={() => setShowMore(false)}
        />
      )}
    </>
  );
};
