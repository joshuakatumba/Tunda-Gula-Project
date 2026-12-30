import { useState, useRef, useEffect } from "react";
import { ChevronDown, Check } from "../../icons";
export const Select = ({
  value,
  onChange,
  options,
  placeholder = "Select...",
  grid = true,
  style
}) => {
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef(null);
  const normalizedOptions = options.map(
    (opt) => typeof opt === "string" ? { value: opt, label: opt } : opt
  );
  const selectedOption = normalizedOptions.find((o) => o.value === value);
  useEffect(() => {
    const handleOutsideClick = (e) => {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setIsOpen(false);
      }
    };
    const handleKeyDown = (e) => {
      if (e.key === "Escape") {
        setIsOpen(false);
      }
    };
    if (isOpen) {
      document.addEventListener("mousedown", handleOutsideClick);
      document.addEventListener("touchstart", handleOutsideClick);
      document.addEventListener("keydown", handleKeyDown);
    }
    return () => {
      document.removeEventListener("mousedown", handleOutsideClick);
      document.removeEventListener("touchstart", handleOutsideClick);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen]);
  return <div ref={containerRef} style={{ position: "relative", width: "100%", ...style }}><button
    type="button"
    onClick={() => setIsOpen(!isOpen)}
    style={{
      width: "100%",
      height: "48px",
      padding: "12px 16px",
      borderRadius: "var(--radius-inputs)",
      border: "1px solid",
      borderColor: isOpen ? "var(--text-primary)" : "rgba(0, 0, 0, 0.1)",
      backgroundColor: "var(--color-paper)",
      color: selectedOption ? "var(--color-obsidian)" : "var(--color-pebble)",
      fontFamily: "var(--font-inter)",
      fontSize: "16px",
      lineHeight: "1.5",
      display: "flex",
      alignItems: "center",
      justifyContent: "space-between",
      cursor: "pointer",
      transition: "border-color 160ms var(--ease-link), box-shadow 160ms var(--ease-link)",
      boxShadow: isOpen ? "0 0 0 4px rgba(0, 0, 0, 0.06)" : "none"
    }}
  ><span style={{ fontWeight: selectedOption ? 500 : 400 }}>{selectedOption ? selectedOption.label : placeholder}</span><ChevronDown
    size={18}
    style={{
      color: "var(--color-slate)",
      transform: isOpen ? "rotate(180deg)" : "rotate(0deg)",
      transition: "transform 220ms var(--ease-height)",
      flexShrink: 0
    }}
  /></button>{isOpen && <div
    style={{
      position: "absolute",
      top: "calc(100% + 8px)",
      left: 0,
      right: 0,
      zIndex: 100,
      background: "var(--color-paper)",
      borderRadius: "20px",
      boxShadow: "var(--shadow-xl)",
      padding: "8px",
      maxHeight: "300px",
      overflowY: "auto",
      scrollbarWidth: "none",
      msOverflowStyle: "none"
    }}
  ><div
    style={{
      display: "grid",
      gridTemplateColumns: grid ? "repeat(2, 1fr)" : "1fr",
      gap: "8px"
    }}
  >{normalizedOptions.map((opt) => {
    const isSelected = opt.value === value;
    return <button
      key={opt.value}
      type="button"
      onClick={() => {
        onChange(opt.value);
        setIsOpen(false);
      }}
      style={{
        minHeight: "44px",
        padding: grid ? "0 14px" : "0 14px",
        borderRadius: grid ? "999px" : "12px",
        border: "none",
        background: isSelected ? "var(--tg-ink)" : "var(--color-fog)",
        color: isSelected ? "var(--tg-ink-text)" : "var(--color-charcoal)",
        fontFamily: "var(--font-inter)",
        fontSize: "14px",
        fontWeight: 500,
        cursor: "pointer",
        display: "flex",
        alignItems: "center",
        justifyContent: grid ? "center" : "space-between",
        gap: "6px",
        transition: "background-color 160ms var(--ease-link), color 160ms var(--ease-link)"
      }}
      onMouseEnter={(e) => {
        if (!isSelected) {
          e.currentTarget.style.background = "color-mix(in srgb, var(--color-fog) 70%, var(--text-primary) 8%)";
          e.currentTarget.style.color = "var(--text-primary)";
        }
      }}
      onMouseLeave={(e) => {
        if (!isSelected) {
          e.currentTarget.style.background = "var(--color-fog)";
          e.currentTarget.style.color = "var(--color-charcoal)";
        }
      }}
    ><span>{opt.label}</span>{isSelected && <Check size={14} />}</button>;
  })}</div></div>}</div>;
};
