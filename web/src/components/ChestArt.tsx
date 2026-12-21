/** The daily chest, drawn in the companions' style: oak, brass bands, and gold inside once it's open. */
export function ChestArt({ open = false, size = 56 }: { open?: boolean; size?: number }) {
  const ink = '#2a2116'
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <ellipse cx="32" cy="57" rx="22" ry="3.5" fill={ink} opacity="0.18" />
      {open && (
        <>
          <path d="M9 24 Q9 8 32 8 Q55 8 55 24 L55 27 L9 27 Z" fill="#7a4b22" stroke={ink} strokeWidth="2.5" strokeLinejoin="round" transform="translate(0 -9) rotate(-8 32 24)" />
          <circle cx="22" cy="30" r="6" fill="#f2c04e" stroke={ink} strokeWidth="2" />
          <circle cx="33" cy="27" r="6.5" fill="#e8b13a" stroke={ink} strokeWidth="2" />
          <circle cx="43" cy="31" r="5.5" fill="#f2c04e" stroke={ink} strokeWidth="2" />
          <path d="M31 25 v4 M20.5 28 v3.5 M42 29 v3.5" stroke="#a8741a" strokeWidth="1.8" strokeLinecap="round" />
        </>
      )}
      <rect x="8" y="30" width="48" height="24" rx="4" fill="#9a6232" stroke={ink} strokeWidth="2.5" />
      <path d="M8 40 H56" stroke={ink} strokeWidth="1.6" opacity="0.35" />
      <rect x="15" y="30" width="5" height="24" fill="#e8b13a" stroke={ink} strokeWidth="1.6" />
      <rect x="44" y="30" width="5" height="24" fill="#e8b13a" stroke={ink} strokeWidth="1.6" />
      {!open && (
        <>
          <path d="M8 31 V24 Q8 12 32 12 Q56 12 56 24 V31 Z" fill="#b37638" stroke={ink} strokeWidth="2.5" strokeLinejoin="round" />
          <path d="M15 31 V20 M20 31 V16.5 M44 31 V16.5 M49 31 V20" stroke={ink} strokeWidth="1.6" />
          <path d="M15 31 V20 Q15 16 17.5 16 L20 16.5 V31 Z M44 16.5 L46.5 16 Q49 16 49 20 V31 H44 Z" fill="#e8b13a" />
        </>
      )}
      <rect x="27" y={open ? 31 : 26} width="10" height="12" rx="2" fill="#f2c04e" stroke={ink} strokeWidth="2" />
      <circle cx="32" cy={open ? 36 : 31} r="1.8" fill={ink} />
      <path d={open ? 'M32 37.5 v2.5' : 'M32 32.5 v2.5'} stroke={ink} strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  )
}
