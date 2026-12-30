/*
 * Loading placeholders shaped like the page that is coming.
 *   <Skeleton />                   one bar (width, height, radius)
 *   <Skeleton.List rows={5} />     rows with an avatar, two lines and an amount
 *   <Skeleton.Cards count={6} />   a grid of product cards
 *   <Skeleton.Stats count={4} chart />  a row of numbers, optionally a bar chart under it
 *   <Skeleton.Detail />            a photo or block on the left, facts and a button on the right
 *   <Skeleton.Table rows={6} cols={4} />
 *   <Skeleton.Chat rows={4} />     message bubbles
 *   <Skeleton.Form fields={4} />
 *   <SkeletonShape shape="list|cards|stats|detail|table|chat|form|lines" />
 */
import React from "react";

const Bar = ({ width = "100%", height = 14, radius = 8, style, className = "" }) => (
  <div className={`tg-skel ${className}`} aria-hidden="true" style={{ width, height, borderRadius: radius, ...style }} />
);

const Wrap = ({ children, label, className = "", style }) => (
  <div className={className} role="status" aria-busy="true" aria-live="polite" aria-label={label} style={style}>
    {children}
  </div>
);

const pick = (arr, i) => arr[i % arr.length];

function List({ rows = 5, avatar = true }) {
  return (
    <Wrap className="tg-skel-wrap">
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="tg-skel-row">
          {avatar && <Bar width={44} height={44} radius={999} />}
          <div className="grow">
            <Bar width={pick(["58%", "44%", "66%", "50%"], i)} height={14} />
            <Bar width={pick(["32%", "40%", "26%"], i)} height={12} />
          </div>
          <Bar width={72} height={14} />
        </div>
      ))}
    </Wrap>
  );
}

function Cards({ count = 6 }) {
  return (
    <Wrap className="tg-skel-cards">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="tg-skel-card">
          <Bar height={0} radius={0} style={{ aspectRatio: "4 / 3", height: "auto" }} />
          <div className="body">
            <Bar width={pick(["70%", "55%", "62%"], i)} height={16} />
            <Bar width="40%" height={14} />
            <Bar width="34%" height={20} style={{ marginTop: 4 }} />
          </div>
        </div>
      ))}
    </Wrap>
  );
}

function Stats({ count = 4, chart = false }) {
  return (
    <Wrap>
      <div className="tg-skel-stats">
        {Array.from({ length: count }).map((_, i) => (
          <div key={i} className="tg-skel-stat">
            <Bar width="46%" height={13} />
            <Bar width={pick(["64%", "52%", "70%"], i)} height={28} />
          </div>
        ))}
      </div>
      {chart && (
        <div className="tg-skel-chart">
          {[42, 64, 38, 80, 56, 72, 48, 90, 60, 68, 44, 76].map((h, i) => (
            <Bar key={i} height={`${h}%`} radius="8px 8px 4px 4px" />
          ))}
        </div>
      )}
    </Wrap>
  );
}

function Detail() {
  return (
    <Wrap className="tg-skel-detail">
      <Bar height="auto" radius={20} style={{ aspectRatio: "4 / 3" }} />
      <div className="side">
        <Bar width="70%" height={28} />
        <Bar width="40%" height={22} />
        <Bar width="90%" height={14} style={{ marginTop: 12 }} />
        <Bar width="80%" height={14} />
        <Bar width="60%" height={14} />
        <Bar width="100%" height={48} radius={999} style={{ marginTop: 16 }} />
      </div>
    </Wrap>
  );
}

function Table({ rows = 6, cols = 4 }) {
  const widths = ["28%", "18%", "16%", "12%", "14%", "10%"];
  return (
    <Wrap className="tg-skel-table">
      <div className="head">
        {Array.from({ length: cols }).map((_, c) => <Bar key={c} width={pick(widths, c)} height={12} />)}
      </div>
      {Array.from({ length: rows }).map((_, r) => (
        <div key={r} className="tr">
          {Array.from({ length: cols }).map((_, c) => (
            <Bar key={c} width={c === 0 ? pick(["30%", "24%", "28%"], r) : pick(widths, c)} height={14} />
          ))}
        </div>
      ))}
    </Wrap>
  );
}

function Chat({ rows = 4 }) {
  return (
    <Wrap className="tg-skel-chat">
      {Array.from({ length: rows }).map((_, i) => (
        <Bar
          key={i}
          className={i % 2 ? "me" : ""}
          width={pick(["62%", "44%", "54%", "36%"], i)}
          height={i % 3 === 0 ? 64 : 44}
          radius={20}
        />
      ))}
    </Wrap>
  );
}

function Form({ fields = 4 }) {
  return (
    <Wrap className="tg-skel-wrap">
      {Array.from({ length: fields }).map((_, i) => (
        <div key={i} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
          <Bar width={pick(["24%", "32%", "20%"], i)} height={12} />
          <Bar height={48} radius={14} />
        </div>
      ))}
      <Bar width={160} height={44} radius={999} style={{ marginTop: 8 }} />
    </Wrap>
  );
}

function Lines({ rows = 4 }) {
  return (
    <Wrap className="tg-skel-wrap" style={{ padding: 20 }}>
      {Array.from({ length: rows }).map((_, i) => <Bar key={i} width={`${Math.max(30, 90 - i * 12)}%`} height={14} />)}
    </Wrap>
  );
}

const SHAPES = { list: List, cards: Cards, stats: Stats, detail: Detail, table: Table, chat: Chat, form: Form, lines: Lines };

/** Pick a placeholder by name; any other props go to that shape. */
export function SkeletonShape({ shape = "lines", ...props }) {
  const Shape = SHAPES[shape] || Lines;
  return <Shape {...props} />;
}

/** One bar. Kept for older callers; the shapes hang off it (Skeleton.List and so on). */
export const Skeleton = ({ width = "100%", height = 20, radius = "var(--radius-cards)", style, shape, ...rest }) =>
  shape ? <SkeletonShape shape={shape} {...rest} /> : <div className="skeleton" style={{ width, height, borderRadius: radius, ...style }} />;

Skeleton.List = List;
Skeleton.Cards = Cards;
Skeleton.Stats = Stats;
Skeleton.Detail = Detail;
Skeleton.Table = Table;
Skeleton.Chat = Chat;
Skeleton.Form = Form;
Skeleton.Lines = Lines;
Skeleton.Shape = SkeletonShape;
Skeleton.Bar = Bar;

export const SkeletonGrid = ({ count = 6 }) => <Cards count={count} />;
export const SkeletonRow = ({ count = 4 }) => <List rows={count} />;
