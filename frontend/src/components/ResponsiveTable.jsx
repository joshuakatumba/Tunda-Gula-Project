import { useState } from "react";
import { Sheet } from "./Sheet";
import { TapCard, Facts } from "./TapCard";

/* A table on wide screens. On a phone each row is one line (the first column, or `title`);
   tapping it opens a sheet with the other columns, and the "action" column in its footer.
   `dot(row)` marks rows waiting for the person. */
export const ResponsiveTable = ({ columns, data, keyField = "id", title, dot }) => {
  const [open, setOpen] = useState(null);
  const cell = (col, row) => (col.render ? col.render(row) : row[col.key]);
  const titleOf = (row) => (title && title(row)) || cell(columns[0], row);
  const isAction = (col) => col.key === "action" || col.key === "_actions";
  const titleKey = title ? null : columns[0]?.key;
  const openTitle = open && titleOf(open);
  return <>
    <div className="desktop-only" style={{ width: "100%", overflowX: "auto" }}><table className="tbl"><thead><tr>{columns.map((col) => <th key={col.key}>{col.label}</th>)}</tr></thead><tbody>{data.map((row, i) => <tr key={row[keyField] || i}>{columns.map((col) => <td key={col.key}>{cell(col, row)}</td>)}</tr>)}</tbody></table></div>
    <div className="mobile-only stack" style={{ gap: 8, padding: 8 }}>{data.map((row, i) => <TapCard key={row[keyField] || i} title={titleOf(row)} dot={dot?.(row)} onClick={() => setOpen(row)} />)}</div>
    {open && <Sheet
      title={<span className="tg-sheet-title">{openTitle}</span>}
      onClose={() => setOpen(null)}
      footer={columns.some(isAction) && <div className="row" style={{ gap: 8, flexWrap: "wrap", justifyContent: "flex-end" }}
        onClickCapture={(e) => { if (e.target.closest("button")) setOpen(null); }}>
        {columns.filter(isAction).map((col) => <span key={col.key}>{cell(col, open)}</span>)}
      </div>}
    >
      <Facts rows={columns.filter((col) => !isAction(col) && col.key !== titleKey).map((col) => [col.label, cell(col, open)])} />
    </Sheet>}
  </>;
};
