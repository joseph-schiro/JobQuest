import { FROG_NAME } from '../game/frog'
import './Frog.css'

export type FrogMood = 'idle' | 'talking' | 'listening' | 'writing' | 'happy'

/** Mossworth himself: a round green frog scribe with gold spectacles, a red bow tie, a notebook and a quill.
 *  Drawn on a 120x120 grid so the sprite and the call scene share it. The mouth follows --mouth (0..1). */
function FrogBody() {
  return (
    <g className="fg-all">
      <ellipse cx="60" cy="115" rx="34" ry="4" fill="#000" opacity="0.18" />
      <g className="fg-body">
        <path d="M28 90 Q22 114 40 115 L80 115 Q98 114 92 90 Z" fill="#74b86a" stroke="#2f6b3a" strokeWidth="1.6" strokeLinejoin="round" />
        <path d="M42 94 Q40 112 52 113 L68 113 Q80 112 78 94 Q60 100 42 94 Z" fill="#eef3c9" />
        {/* feet */}
        <path d="M30 113 q-8 1 -10 -2 q3 -1 6 0 q-2 -3 1 -4 q3 1 4 3 q1 -4 4 -3 q1 3 -1 6z" fill="#74b86a" stroke="#2f6b3a" strokeWidth="1.2" />
        <path d="M90 113 q8 1 10 -2 q-3 -1 -6 0 q2 -3 -1 -4 q-3 1 -4 3 q-1 -4 -4 -3 q-1 3 1 6z" fill="#74b86a" stroke="#2f6b3a" strokeWidth="1.2" />
        {/* notebook in the left hand */}
        <g className="fg-book">
          <rect x="17" y="91" width="25" height="19" rx="2.5" fill="#fbf7e8" stroke="#8a7a52" strokeWidth="1.2" transform="rotate(-10 29 100)" />
          <path d="M21 97 h15 M21.5 101 h13 M22 105 h14" stroke="#b8ad8a" strokeWidth="1.2" transform="rotate(-10 29 100)" />
          <path className="fg-ink" d="M21 97 h15 M21.5 101 h13" stroke="#2f4a6b" strokeWidth="1.3" transform="rotate(-10 29 100)" />
          <ellipse cx="38" cy="106" rx="5.5" ry="4.5" fill="#74b86a" stroke="#2f6b3a" strokeWidth="1.2" />
        </g>
        {/* quill in the right hand */}
        <g className="fg-quill">
          <path d="M84 104 Q92 86 106 76 Q100 92 88 105 Z" fill="#fdfaf0" stroke="#9c9378" strokeWidth="1.1" />
          <path d="M86 103 Q95 89 104 79" stroke="#c9bf9c" strokeWidth="0.9" fill="none" />
          <path d="M84 104 l-3 6" stroke="#2f4a6b" strokeWidth="1.6" strokeLinecap="round" />
          <ellipse cx="84" cy="106" rx="5.5" ry="4.5" fill="#74b86a" stroke="#2f6b3a" strokeWidth="1.2" />
        </g>
        {/* bow tie */}
        <path d="M51 88 L59 92 L51 96 Z M69 88 L61 92 L69 96 Z" fill="#c8553d" stroke="#8e3626" strokeWidth="1" strokeLinejoin="round" />
        <rect x="57.5" y="89.5" width="5" height="5" rx="1.5" fill="#d96b52" stroke="#8e3626" strokeWidth="1" />
      </g>
      <g className="fg-head">
        <path d="M17 62 Q16 38 38 33 Q60 29 82 33 Q104 38 103 62 Q102 86 60 89 Q18 86 17 62 Z" fill="#7fc173" stroke="#2f6b3a" strokeWidth="1.6" strokeLinejoin="round" />
        <path className="fg-throat" d="M40 80 Q60 92 80 80 Q60 86 40 80 Z" fill="#eef3c9" opacity="0.9" />
        {/* eye bumps */}
        <circle cx="41" cy="33" r="14" fill="#7fc173" stroke="#2f6b3a" strokeWidth="1.6" />
        <circle cx="79" cy="33" r="14" fill="#7fc173" stroke="#2f6b3a" strokeWidth="1.6" />
        <g className="fg-eyes">
          <circle cx="41" cy="33" r="9.5" fill="#fff" />
          <circle cx="79" cy="33" r="9.5" fill="#fff" />
          <g className="fg-pupils">
            <circle cx="42" cy="34" r="4.3" fill="#1d2a22" />
            <circle cx="80" cy="34" r="4.3" fill="#1d2a22" />
            <circle cx="43.5" cy="32.5" r="1.4" fill="#fff" />
            <circle cx="81.5" cy="32.5" r="1.4" fill="#fff" />
          </g>
        </g>
        <g className="fg-lids" fill="#7fc173" stroke="#2f6b3a" strokeWidth="1.2">
          <path d="M31 33 a10 10 0 0 1 20 0 z" />
          <path d="M69 33 a10 10 0 0 1 20 0 z" />
        </g>
        {/* spectacles */}
        <g fill="none" stroke="#b8902f" strokeWidth="1.8">
          <circle cx="41" cy="33" r="11" />
          <circle cx="79" cy="33" r="11" />
          <path d="M52 33 Q60 29 68 33" />
        </g>
        <ellipse cx="29" cy="65" rx="6" ry="3.5" fill="#f2a0a0" opacity="0.6" />
        <ellipse cx="91" cy="65" rx="6" ry="3.5" fill="#f2a0a0" opacity="0.6" />
        <circle cx="53" cy="52" r="1.3" fill="#2f6b3a" />
        <circle cx="67" cy="52" r="1.3" fill="#2f6b3a" />
        {/* the mouth: a smile that opens with --mouth */}
        <path className="fg-mouth-open" d="M38 64 Q60 70 82 64 Q78 84 60 85 Q42 84 38 64 Z" fill="#8c2f39" stroke="#2f6b3a" strokeWidth="1.4" />
        <path className="fg-tongue" d="M48 78 Q60 72 72 78 Q66 84 60 84 Q54 84 48 78 Z" fill="#e7798b" />
        <path className="fg-smile" d="M37 63 Q60 77 83 63" fill="none" stroke="#2f6b3a" strokeWidth="2" strokeLinecap="round" />
      </g>
      <g className="fg-sparkle" fill="#f2c14e">
        <path d="M14 22 l2 5 5 2 -5 2 -2 5 -2 -5 -5 -2 5 -2z" />
        <path d="M104 18 l1.6 4 4 1.6 -4 1.6 -1.6 4 -1.6 -4 -4 -1.6 4 -1.6z" />
      </g>
    </g>
  )
}

export function FrogSprite({ mood = 'idle', size = 48, title }: { mood?: FrogMood; size?: number; title?: string }) {
  return (
    <svg className={`frog-svg fg-${mood}`} width={size} height={size} viewBox="0 0 120 120" role="img" aria-label={title ?? `${FROG_NAME} the frog`}>
      <FrogBody />
    </svg>
  )
}

/** Mossworth on a video call, in his pond-side study (16:10). The mouth follows --mouth set on a parent. */
export function FrogScene({ mood }: { mood: FrogMood }) {
  return (
    <svg className={`frog-scene fg-${mood}`} viewBox="0 0 480 300" preserveAspectRatio="xMidYMid slice" role="img" aria-label={`${FROG_NAME} on video`}>
      <defs>
        <linearGradient id="fs-wall" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#2f4f4a" />
          <stop offset="1" stopColor="#243d39" />
        </linearGradient>
        <linearGradient id="fs-pond" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#bfe3d6" />
          <stop offset="1" stopColor="#7cc0b0" />
        </linearGradient>
        <radialGradient id="fs-lamp" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor="#ffe6a8" stopOpacity="0.5" />
          <stop offset="1" stopColor="#ffe6a8" stopOpacity="0" />
        </radialGradient>
        <radialGradient id="fs-vignette" cx="0.5" cy="0.45" r="0.75">
          <stop offset="0.6" stopColor="#000" stopOpacity="0" />
          <stop offset="1" stopColor="#000" stopOpacity="0.4" />
        </radialGradient>
      </defs>
      <rect width="480" height="300" fill="url(#fs-wall)" />
      {/* round window onto the pond */}
      <g>
        <circle cx="96" cy="100" r="58" fill="#1b2e2b" />
        <circle cx="96" cy="100" r="52" fill="url(#fs-pond)" />
        <ellipse cx="80" cy="118" rx="16" ry="6" fill="#5aa86a" />
        <path d="M80 118 l8 -4" stroke="#7cc0b0" strokeWidth="2" />
        <ellipse cx="114" cy="96" rx="11" ry="4" fill="#5aa86a" />
        <circle cx="117" cy="92" r="4" fill="#f6b8c8" />
        <path d="M60 70 q10 -8 22 -4 q8 -10 20 -4" stroke="#fff" strokeWidth="2" fill="none" opacity="0.6" />
        <path d="M96 48 V152 M44 100 H148" stroke="#1b2e2b" strokeWidth="5" />
      </g>
      {/* shelf of scrolls and books */}
      <g>
        <rect x="330" y="62" width="122" height="7" rx="2" fill="#6b4a2e" />
        <rect x="330" y="122" width="122" height="7" rx="2" fill="#6b4a2e" />
        {[['#c8553d', 336, 24], ['#e8c46a', 348, 28], ['#5aa86a', 360, 22], ['#4a7fb5', 372, 26], ['#b07cc6', 384, 20]].map(([c, x, h]) => (
          <rect key={x as number} x={x as number} y={62 - (h as number)} width="10" height={h as number} rx="1.5" fill={c as string} />
        ))}
        <g fill="#f4ecd2" stroke="#a8996e" strokeWidth="1.2">
          <rect x="402" y="48" width="40" height="10" rx="5" />
          <rect x="398" y="38" width="36" height="10" rx="5" />
        </g>
        <g fill="#f4ecd2" stroke="#a8996e" strokeWidth="1.2">
          <rect x="338" y="108" width="36" height="10" rx="5" />
          <rect x="378" y="108" width="30" height="10" rx="5" />
        </g>
        <path d="M416 122 q6 -24 20 -28 q-4 12 2 28 z" fill="#5aa86a" />
      </g>
      <circle cx="240" cy="96" r="150" fill="url(#fs-lamp)" />
      {/* the frog, big and centered */}
      <g transform="translate(140 52) scale(1.72)">
        <FrogBody />
      </g>
      {/* desk edge with an ink pot */}
      <rect y="262" width="480" height="38" fill="#6b4a2e" />
      <rect y="258" width="480" height="7" fill="#7d5838" />
      <g>
        <path d="M392 262 q0 -18 12 -18 q12 0 12 18 z" fill="#2d3c4f" />
        <rect x="398" y="238" width="12" height="7" rx="2" fill="#1f2a38" />
      </g>
      <rect x="60" y="246" width="70" height="14" rx="2" fill="#f4ecd2" transform="rotate(-4 95 253)" />
      <rect width="480" height="300" fill="url(#fs-vignette)" pointerEvents="none" />
    </svg>
  )
}
