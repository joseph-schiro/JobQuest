import './Dragon.css'

export type DragonMood = 'idle' | 'talking' | 'listening' | 'thinking' | 'happy' | 'asking'

/** The interviewer: a friendly dragon in a blazer, in its office-lair, drawn for a 16:10 video tile.
 *  The jaw follows the CSS variable --mouth (0..1), which the call sets on a parent from the speech's word timing. */
export function DragonScene({ mood, name, portrait = false }: { mood: DragonMood; name?: string; portrait?: boolean }) {
  return (
    <svg className={`dragon-scene mood-${mood}`} viewBox={portrait ? '140 -12 200 200' : '0 0 480 300'} preserveAspectRatio="xMidYMid slice" role="img" aria-label={`${name ?? 'The dragon interviewer'} on video`}>
      <defs>
        <linearGradient id="dz-wall" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#3b3355" />
          <stop offset="1" stopColor="#2a2440" />
        </linearGradient>
        <linearGradient id="dz-sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ffb98a" />
          <stop offset="1" stopColor="#ffe3a8" />
        </linearGradient>
        <radialGradient id="dz-lamp" cx="0.5" cy="0.5" r="0.5">
          <stop offset="0" stopColor="#ffd98a" stopOpacity="0.55" />
          <stop offset="1" stopColor="#ffd98a" stopOpacity="0" />
        </radialGradient>
        <linearGradient id="dz-scale" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#4fc4ad" />
          <stop offset="1" stopColor="#2f9a86" />
        </linearGradient>
        <linearGradient id="dz-blazer" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#34407a" />
          <stop offset="1" stopColor="#252e5c" />
        </linearGradient>
        <radialGradient id="dz-vignette" cx="0.5" cy="0.45" r="0.75">
          <stop offset="0.6" stopColor="#000" stopOpacity="0" />
          <stop offset="1" stopColor="#000" stopOpacity="0.45" />
        </radialGradient>
      </defs>

      {/* the room */}
      <rect width="480" height="300" fill="url(#dz-wall)" />
      <rect y="232" width="480" height="68" fill="#231d36" />
      <g className="dz-window">
        <rect x="34" y="40" width="112" height="92" rx="6" fill="#1b1630" />
        <rect x="40" y="46" width="100" height="80" rx="3" fill="url(#dz-sky)" />
        <circle cx="112" cy="76" r="12" fill="#fff4d6" />
        <path d="M40 112 L66 84 L82 100 L102 76 L140 112 L140 126 L40 126 Z" fill="#7a5a8c" />
        <path d="M40 120 L70 100 L96 116 L120 98 L140 116 L140 126 L40 126 Z" fill="#5b4472" />
        <path d="M90 46 V126 M40 86 H140" stroke="#1b1630" strokeWidth="4" />
      </g>
      <g className="dz-shelf">
        <rect x="338" y="58" width="118" height="8" rx="2" fill="#6b4a2e" />
        <rect x="338" y="118" width="118" height="8" rx="2" fill="#6b4a2e" />
        {[['#e8463c', 344, 22], ['#ffcf4a', 356, 26], ['#4aa3ff', 368, 20], ['#7fae66', 380, 24], ['#b97cff', 392, 18], ['#f08a4b', 404, 26]].map(([c, x, h]) => (
          <rect key={x as number} x={x as number} y={58 - (h as number)} width="10" height={h as number} rx="1.5" fill={c as string} />
        ))}
        <rect x="420" y="40" width="28" height="18" rx="3" fill="#c9a24a" />
        {[['#4fc4ad', 348, 24], ['#e8463c', 362, 20], ['#ffcf4a', 376, 28], ['#4aa3ff', 392, 22]].map(([c, x, h]) => (
          <rect key={`b${x}`} x={x as number} y={118 - (h as number)} width="12" height={h as number} rx="1.5" fill={c as string} />
        ))}
        <path d="M418 118 q6 -26 22 -30 q-4 14 4 30 z" fill="#7fae66" />
      </g>
      <circle cx="240" cy="110" r="150" fill="url(#dz-lamp)" />
      <g className="dz-hoard">
        {[[392, 262, 9], [410, 256, 9], [428, 262, 9], [446, 258, 8], [402, 246, 8], [420, 242, 8], [438, 248, 8], [412, 232, 7], [430, 230, 7]].map(([x, y, r]) => (
          <g key={`${x}-${y}`}>
            <ellipse cx={x} cy={y} rx={r} ry={r * 0.6} fill="#f5c04a" stroke="#b8861a" strokeWidth="1.2" />
            <ellipse cx={x - r * 0.25} cy={y - r * 0.15} rx={r * 0.35} ry={r * 0.18} fill="#ffe8a3" />
          </g>
        ))}
        <path className="dz-gem" d="M452 236 l8 -8 l8 8 l-8 10 z" fill="#4aa3ff" stroke="#1d6fb8" strokeWidth="1" />
      </g>

      {/* the interviewer */}
      <g className="dz-body">
        <g className="dz-wing left">
          <path d="M150 222 Q96 170 70 112 Q92 128 108 124 Q100 150 122 158 Q118 178 150 186 Z" fill="#7d5fb8" stroke="#4e3a7a" strokeWidth="2" />
          <path d="M150 222 L70 112 M150 222 L108 124 M150 222 L122 158" stroke="#4e3a7a" strokeWidth="1.5" opacity="0.6" />
        </g>
        <g className="dz-wing right">
          <path d="M330 222 Q384 170 410 112 Q388 128 372 124 Q380 150 358 158 Q362 178 330 186 Z" fill="#7d5fb8" stroke="#4e3a7a" strokeWidth="2" />
          <path d="M330 222 L410 112 M330 222 L372 124 M330 222 L358 158" stroke="#4e3a7a" strokeWidth="1.5" opacity="0.6" />
        </g>

        {/* blazer, shirt and tie */}
        <path d="M104 300 Q112 236 174 218 L208 208 Q240 226 272 208 L306 218 Q368 236 376 300 Z" fill="url(#dz-blazer)" stroke="#1a2148" strokeWidth="2" />
        <path d="M214 210 L240 262 L266 210 Q240 226 214 210 Z" fill="#f4f1ff" />
        <path d="M206 212 L230 262 L212 300 L176 300 Q190 260 186 222 Z" fill="#2a3466" />
        <path d="M274 212 L250 262 L268 300 L304 300 Q290 260 294 222 Z" fill="#2a3466" />
        <path d="M233 226 L247 226 L252 268 L240 284 L228 268 Z" fill="#d64545" />
        <path d="M232 214 L248 214 L245 228 L235 228 Z" fill="#b53434" />
        <circle cx="286" cy="250" r="5" fill="#ffcf4a" stroke="#b8861a" strokeWidth="1" />

        {/* neck */}
        <path d="M206 150 Q203 192 210 214 L270 214 Q277 192 274 150 Z" fill="url(#dz-scale)" />
        <path d="M224 160 Q222 196 227 212 L253 212 Q258 196 256 160 Z" fill="#f6e7b8" />
        <path d="M226 176 H254 M225 190 H255 M226 203 H254" stroke="#e0c98d" strokeWidth="2" />

        <g className="dz-head">
          {/* horns, frills and crest */}
          <path className="dz-horn" d="M186 52 Q164 14 182 0 Q182 28 200 44 Z" fill="#f3e9d2" stroke="#c8b892" strokeWidth="1.5" />
          <path className="dz-horn" d="M294 52 Q316 14 298 0 Q298 28 280 44 Z" fill="#f3e9d2" stroke="#c8b892" strokeWidth="1.5" />
          <g className="dz-frill left">
            <path d="M166 92 Q130 70 118 82 Q134 88 124 100 Q140 102 130 116 Q150 112 166 112 Z" fill="#f08a4b" stroke="#b85a26" strokeWidth="1.5" />
          </g>
          <g className="dz-frill right">
            <path d="M314 92 Q350 70 362 82 Q346 88 356 100 Q340 102 350 116 Q330 112 314 112 Z" fill="#f08a4b" stroke="#b85a26" strokeWidth="1.5" />
          </g>
          <path d="M226 34 l6 -12 l6 12 z M238 32 l6 -14 l6 14 z M250 34 l6 -12 l6 12 z" fill="#f08a4b" stroke="#b85a26" strokeWidth="1" />

          {/* head */}
          <ellipse cx="240" cy="92" rx="80" ry="62" fill="url(#dz-scale)" stroke="#23756a" strokeWidth="2" />
          <path d="M196 66 q8 -6 16 0 M268 66 q8 -6 16 0" stroke="#3a9e8b" strokeWidth="2" fill="none" opacity="0.6" />

          {/* mouth (behind the jaw) and jaw */}
          <g className="dz-mouth">
            <ellipse cx="240" cy="150" rx="40" ry="20" fill="#5a1f2e" />
            <ellipse cx="240" cy="160" rx="22" ry="9" fill="#e0606e" />
          </g>
          <g className="dz-jaw">
            <path d="M188 146 Q240 196 292 146 Q282 176 240 180 Q198 176 188 146 Z" fill="#2f9a86" stroke="#23756a" strokeWidth="2" />
            <path d="M206 160 Q240 182 274 160" stroke="#f6e7b8" strokeWidth="5" fill="none" strokeLinecap="round" opacity="0.8" />
          </g>
          {/* snout */}
          <ellipse cx="240" cy="134" rx="58" ry="30" fill="#5ccfb8" stroke="#23756a" strokeWidth="2" />
          <ellipse className="dz-nostril" cx="222" cy="126" rx="5" ry="3.5" fill="#1f5e55" />
          <ellipse className="dz-nostril" cx="258" cy="126" rx="5" ry="3.5" fill="#1f5e55" />
          <path d="M214 156 l5 9 l5 -9 z M256 156 l5 9 l5 -9 z" fill="#fffdf5" stroke="#d8d0b8" strokeWidth="0.8" />
          <path className="dz-smile" d="M206 150 Q240 164 274 150" stroke="#23756a" strokeWidth="3" fill="none" strokeLinecap="round" />
          <ellipse cx="190" cy="132" rx="11" ry="6" fill="#ff8fa3" opacity="0.4" />
          <ellipse cx="290" cy="132" rx="11" ry="6" fill="#ff8fa3" opacity="0.4" />

          {/* eyes */}
          <g className="dz-eyes">
            <ellipse cx="208" cy="86" rx="22" ry="25" fill="#ffffff" />
            <ellipse cx="272" cy="86" rx="22" ry="25" fill="#ffffff" />
            <g className="dz-pupils">
              <circle cx="210" cy="89" r="12" fill="#f0a830" />
              <circle cx="274" cy="89" r="12" fill="#f0a830" />
              <circle cx="211" cy="90" r="6.5" fill="#1b1430" />
              <circle cx="275" cy="90" r="6.5" fill="#1b1430" />
              <circle cx="214" cy="85" r="3" fill="#ffffff" />
              <circle cx="278" cy="85" r="3" fill="#ffffff" />
            </g>
            <g className="dz-lids" fill="#3fae9a">
              <ellipse cx="208" cy="86" rx="23" ry="26" />
              <ellipse cx="272" cy="86" rx="23" ry="26" />
            </g>
          </g>
          {/* round glasses */}
          <g fill="none" stroke="#d9a62e" strokeWidth="3.5">
            <circle cx="208" cy="88" r="27" />
            <circle cx="272" cy="88" r="27" />
            <path d="M235 86 Q240 81 245 86" />
            <path d="M181 84 L166 80 M299 84 L314 80" />
          </g>
          <g className="dz-brows" fill="#23756a">
            <path className="b-left" d="M184 54 Q206 42 228 52 Q206 50 184 60 Z" />
            <path className="b-right" d="M252 52 Q274 42 296 54 L296 60 Q274 50 252 52 Z" />
          </g>
        </g>

        {/* clipboard (comes up while thinking) */}
        <g className="dz-clipboard">
          <rect x="128" y="226" width="70" height="86" rx="6" fill="#a87442" stroke="#6b4a2e" strokeWidth="2" />
          <rect x="136" y="240" width="54" height="66" rx="2" fill="#fffdf5" />
          <rect x="150" y="220" width="26" height="12" rx="3" fill="#9aa3b5" />
          <path d="M142 252 H184 M142 262 H178 M142 272 H184 M142 282 H170" stroke="#9aa3b5" strokeWidth="2.5" />
          <ellipse cx="200" cy="250" rx="14" ry="11" fill="#3fae9a" stroke="#23756a" strokeWidth="2" />
        </g>

        {/* smoke puffs from the nostrils */}
        <g className="dz-smoke" fill="#e8e4f4">
          <circle cx="222" cy="116" r="6" />
          <circle cx="258" cy="116" r="6" />
          <circle cx="216" cy="102" r="8" />
          <circle cx="264" cy="102" r="8" />
        </g>
      </g>
      <g className="dz-sparkles" fill="#ffe27a">
        <path d="M120 70 l3 7 7 3 -7 3 -3 7 -3 -7 -7 -3 7 -3z" />
        <path d="M360 60 l2.5 6 6 2.5 -6 2.5 -2.5 6 -2.5 -6 -6 -2.5 6 -2.5z" />
        <path d="M340 160 l2 5 5 2 -5 2 -2 5 -2 -5 -5 -2 5 -2z" />
      </g>
      <rect width="480" height="300" fill="url(#dz-vignette)" pointerEvents="none" />
    </svg>
  )
}
