import { useId } from 'react'

export default function DoomArt({ portrait = false, variant }: { portrait?: boolean; variant?: 'screen' | 'emperor' }) {
  const id = useId()
  const paint = (name: string) => `url(#${id}-${name})`
  const filter = variant === 'screen' ? 'grayscale(1) sepia(.46) hue-rotate(164deg) saturate(1.35) brightness(1.65)' : variant === 'emperor' ? 'grayscale(1) sepia(.26) brightness(2.3)' : 'grayscale(1) sepia(.65) hue-rotate(30deg) saturate(1.4) brightness(1.65)'
  return (
    <svg aria-hidden="true" viewBox={variant === 'screen' ? '626 65 230 310' : portrait ? '570 13 365 397' : '0 0 1050 410'} preserveAspectRatio="xMidYMid slice" className="absolute inset-0 size-full" style={portrait ? { filter } : undefined}>
      <defs>
        <linearGradient id={`${id}-steel`} x2=".93" y2=".6" gradientUnits="objectBoundingBox">
          <stop stopColor="#ab4750"/><stop offset=".27" stopColor="#743039"/><stop offset=".62" stopColor="#431a23"/><stop offset="1" stopColor="#1a0c11"/>
        </linearGradient>
        <linearGradient id={`${id}-hood`} x2=".85" y2="1" gradientUnits="objectBoundingBox">
          <stop stopColor={variant === 'emperor' ? '#ded4bb' : '#742b35'}/><stop offset=".49" stopColor={variant === 'emperor' ? '#8d806e' : '#39151e'}/><stop offset="1" stopColor="#140a0e"/>
        </linearGradient>
        <linearGradient id={`${id}-veil`}>
          <stop stopColor="#160e11"/><stop offset=".31" stopColor="#160e11" stopOpacity=".97"/><stop offset=".52" stopColor="#160e11" stopOpacity=".53"/><stop offset=".76" stopColor="#160e11" stopOpacity="0"/>
        </linearGradient>
        <pattern id={`${id}-dots`} width="5" height="5" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".95" fill="#12080b"/></pattern>
        <pattern id={`${id}-hatch`} width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(27)"><path d="M0 0v4" stroke="#160a0e" strokeWidth="1.4"/></pattern>
        <pattern id={`${id}-citylines`} width="7" height="9" patternUnits="userSpaceOnUse"><path d="M2 2h2v3H2z" fill="#a64650" opacity=".52"/></pattern>
        <filter id={`${id}-ink`}><feTurbulence type="fractalNoise" baseFrequency=".73" numOctaves="3" stitchTiles="stitch"/></filter>
        <clipPath id={`${id}-face`}><path d="m715 82 45 5 49 28 29 51-8 63-38 68-44 29-49-22-38-62-24-51 12-57 31-40Z"/></clipPath>
      </defs>
      <rect width="1050" height="410" fill="#291219"/>
      <path d="M575 0h475v410H490z" fill="#4b202a"/>
      <path d="M922 0h128v410H846z" fill="#2e151d"/>
      <path d="M628 0 469 410M929 0l-74 410M1048 94 907 124M1050 313l-170 20" fill="none" stroke="#9a414a" strokeOpacity=".45" strokeWidth="2"/>
      <circle cx="841" cy="125" r="159" fill="#84303c" opacity=".48"/>
      <circle cx="841" cy="125" r="159" fill={paint('dots')} opacity=".58"/>
      <path d="M910 300v-77h11v-32l12-30 12 30v24h11v-58l7-11 8-47 9 47 8 11v62h8v-15l13-25 13 25v42h14v-61l8-22 8 21v116z" fill="#180e14" stroke="#71303a" strokeWidth="2"/>
      <path d="M920 231h127v70H920z" fill={paint('citylines')}/>
      <path d="m891 298 159-48v160H857z" fill="#1e1017" opacity=".8"/>
      <g stroke="#a2454c" strokeOpacity=".34" fill="none">
        <path d="m917 361 131-60m-141 75 141-57m-134 65 134-52m-145 65 145-44m-125 43 125-29M533 67l103-43m-109 63 109-48m-106 66 97-47"/>
        <path d="M932 69h73m-68 6h51m-47 6h29M958 280h88m-92 5h67"/>
      </g>
      <path d="M469 410q28-46 77-73l58-36 12-121 46-95 40-47 62-42 58 34 51 67 40 102 17 104 66 57 37 50Z" fill="#150b10" stroke="#10080b" strokeWidth="8"/>
      <path d="m494 410 72-59 60-26-23-40 12-64 2-55 43-88 43-43 62-34 57 37 42 55 42 102 10 101 57 54 40 60Z" fill={paint('hood')} stroke="#77303a" strokeWidth="2"/>
      <path d="m765 2-42 37-50 63-30 59-10 60-12 51-11-48 14-64 35-75 52-55Z" fill="#8d3a44" opacity=".65"/>
      <path d="m766 5 51 37 38 59 40 98 9 83-40-36-16-73-34-63-41-36-48-18zM653 181l-25 88 32 65-36-29-26 65 67 40h-83l-19-60 58-50-9-39z" fill="#261018"/>
      <path d="M755 52q45 9 82 54l27 57 1 50-31 74-55 63-62-10-48-45-36-65-5-53 17-49 40-48Z" fill="#13090d" stroke="#a3444c" strokeWidth="3"/>
      <path d="m715 82 45 5 49 28 29 51-8 63-38 68-44 29-49-22-38-62-24-51 12-57 31-40Z" fill={paint('steel')} stroke="#b75a5e" strokeWidth="3"/>
      <g clipPath={paint('face')}>
        <path d="m715 82 20 42 17 44 6 36 36-39 44 1-29-51-49-28Z" fill="#9d444c" opacity=".73"/>
        <path d="m715 82-35 12-31 40-12 57 45-30 38 12 14-40z" fill="#7b333e"/>
        <path d="m758 204 29-24 51-14-8 63-38 68-44 29 17-63z" fill="#32131d"/>
        <path d="m637 191 31 7 27 26 8 50 45 52-49-22-38-62z" fill="#421c27"/>
        <path d="m654 182 32-19 36 14 19 25-40-7-20-11-21 8zM767 199l23-26 48-8-8 25-35 1z" fill="#160c10" stroke="#cb6870" strokeWidth="2"/>
        <path d="m675 181 13-6 18 11-17 1zm117 5 12-8 19-4-13 10z" fill="#eab2a6"/>
        <path d="m736 145 16 32 15 48-19 10-25-11 11-25z" fill="#a45156" stroke="#30141c" strokeWidth="2"/>
        <path d="m751 176 17 49-20 10 5-15z" fill="#48202a"/>
        <path d="m704 243 29-12 18 9 21-6 28-12-13 36-34 18-35-11Z" fill="#201016" stroke="#a75359" strokeWidth="2"/>
        <path d="m719 241 7 22m6-27 8 32m7-28 5 31m8-32 3 26m9-31 1 25m10-32-2 24" stroke="#995059" strokeWidth="3"/>
        <path d="m712 276 42 11 37-19-13 26-29 14-27-15z" fill="#8b414c"/>
        <path d="m751 288 2 19 26-14 12-25z" fill="#562733"/>
        <path d="M651 207l31 10 20 32m-43-30 24 10 10 16m116-30-20 18m33-29-13 7m-161-53 29-44 35-15m-28 15 25-9m70 3 28 20 16 22m-42-30 19 12 10 14" fill="none" stroke="#d77778" strokeOpacity=".58"/>
        <path d="m637 193 34 3 23 20 7 52 44 57-55-12zm151 16 50-27 14 58-62 61-28 14 30-52z" fill={paint('hatch')} opacity=".6"/>
        <g fill="#d47a7c" stroke="#371822" strokeWidth="1.5"><circle cx="657" cy="161" r="4"/><circle cx="697" cy="107" r="4"/><circle cx="799" cy="129" r="4"/><circle cx="819" cy="204" r="4"/><circle cx="680" cy="226" r="4"/><circle cx="702" cy="283" r="4"/><circle cx="798" cy="274" r="4"/></g>
      </g>
      <path d="m614 282 34 36 25 16 50 23 44 7 54-36 38-46 22-59 27 66 14 27-34 3-71 91H627l-50-46z" fill="#31151e" stroke="#73303a" strokeWidth="2"/>
      <path d="m595 341 40 17 50 52h-49l-33-21-21-37zm70 2 54 26 36 6-46 34zm181-40-27 38-56 52 76-35 48-40-13-50z" fill="#602631"/>
      <path d="m627 346 53 37 20 27m136-59-79 59m118-65-49 44m-178-62 55 32m144-57 29-63m-254-30 19-58 33-45m41-51 46-38 43 32" fill="none" stroke="#b14b54" strokeOpacity=".56" strokeWidth="2"/>
      <path d="M497 410 578 349l36 9 45 52zm339 0 55-71 42 8 80 63zM630 150l38-67 74-65-37 16-45 47z" fill={paint('hatch')} opacity=".76"/>
      <g fill="#33151d" stroke="#9d454f" strokeWidth="3"><ellipse cx="631" cy="391" rx="29" ry="24"/><ellipse cx="879" cy="389" rx="31" ry="25"/></g>
      <g fill="none" stroke="#a14a53" opacity=".65"><ellipse cx="631" cy="391" rx="20" ry="16"/><ellipse cx="879" cy="389" rx="22" ry="17"/><path d="m611 390 32-10m226 16 24-13"/></g>
      <rect width="1050" height="410" fill={paint('dots')} opacity=".29"/>
      <rect width="1050" height="410" fill={paint('veil')}/>
      <rect width="1050" height="410" filter={paint('ink')} opacity=".22" style={{mixBlendMode:'soft-light'}}/>
    </svg>
  )
}
