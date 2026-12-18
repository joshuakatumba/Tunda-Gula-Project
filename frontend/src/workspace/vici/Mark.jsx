/** Vici's mark: a V grown from two leaves. The second leaf is lighter, so it reads on any background in one colour. */
export const ViciMark = ({ size = 20 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">
    <path d="M11.4 21.5C4.6 18.6 1.2 11.6 2 3c7 2.2 10.6 9 9.4 18.5Z" />
    <path d="M13.2 21.5C12.4 13.6 15 7.6 22 5.2c.6 7.4-2.4 13.6-8.8 16.3Z" opacity=".55" />
  </svg>
);
