/**
 * Logo — the KORA brand mark: a glowing "knowledge core" with two nodes
 * orbiting it (retrieval / radar motif). Animated with SMIL so rotation is
 * always centered and dependency-free.
 *
 * Props:
 *   size        : px size of the mark
 *   withWordmark: render "KORA" + tagline beside the mark
 *   animated    : toggle the orbit animation (default true)
 */
export default function Logo({ size = 30, withWordmark = false, tagline = true, animated = true }) {
  return (
    <div className="flex items-center gap-2.5">
      <svg width={size} height={size} viewBox="0 0 48 48" fill="none" aria-label="KORA">
        <defs>
          <radialGradient id="kora-core" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="#FFC089" />
            <stop offset="55%" stopColor="#FB6514" />
            <stop offset="100%" stopColor="#E85D04" />
          </radialGradient>
          <filter id="kora-glow" x="-50%" y="-50%" width="200%" height="200%">
            <feGaussianBlur stdDeviation="1.6" result="b" />
            <feMerge>
              <feMergeNode in="b" />
              <feMergeNode in="SourceGraphic" />
            </feMerge>
          </filter>
        </defs>

        {/* Orbit ring */}
        <circle cx="24" cy="24" r="15" stroke="#CBD5E1" strokeWidth="2" fill="none" />
        <circle cx="24" cy="24" r="15" stroke="#FB6514" strokeWidth="2" fill="none"
          strokeDasharray="6 88" strokeLinecap="round" className="opacity-70" />

        {/* Core */}
        <circle cx="24" cy="24" r="5.5" fill="url(#kora-core)" filter="url(#kora-glow)" />

        {/* Orbiting node — orange (fast, clockwise) */}
        <g>
          <circle cx="39" cy="24" r="3.2" fill="#FB6514" />
          {animated && (
            <animateTransform attributeName="transform" type="rotate"
              from="0 24 24" to="360 24 24" dur="6s" repeatCount="indefinite" />
          )}
        </g>

        {/* Orbiting node — navy-blue (slower, counter-clockwise) */}
        <g>
          <circle cx="9" cy="24" r="2.2" fill="#3B82F6" />
          {animated && (
            <animateTransform attributeName="transform" type="rotate"
              from="360 24 24" to="0 24 24" dur="9s" repeatCount="indefinite" />
          )}
        </g>
      </svg>

      {withWordmark && (
        <div className="leading-none">
          <div className="font-display text-lg font-bold tracking-tight text-gray-900">KORA</div>
          {tagline && (
            <div className="mt-0.5 text-[10px] font-medium uppercase tracking-[0.18em] text-gray-500">
              Ask · Retrieve · Know
            </div>
          )}
        </div>
      )}
    </div>
  );
}
