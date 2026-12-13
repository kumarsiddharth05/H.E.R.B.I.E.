import { useId } from 'react'
import DoomArt from './DoomArt'
import type { Art } from './editorial'

const palette = {
  reed: ['#182933', '#58808a', '#bfab95', '#213c52'],
  surfer: ['#142736', '#44667a', '#c0d2da', '#375362'],
  venom: ['#231f30', '#53516c', '#d7d1cd', '#1c1923'],
  wanda: ['#2c1722', '#7f3c47', '#e3ad96', '#903846'],
  'wanda-film': ['#2b1821', '#78403f', '#d7a892', '#703136'],
  latveria: ['#232922', '#566455', '#bab897', '#343e32'],
}

export default function Illustration({ art }: { art?: Art }) {
  const id = useId()
  if (art === 'doom') return <DoomArt portrait/>
  if (art === 'doom-screen') return <DoomArt portrait variant="screen"/>
  if (art === 'doom-emperor') return <DoomArt portrait variant="emperor"/>
  if (!art || !palette[art]) return <div className="absolute inset-0 grid place-items-center bg-surface p-3 text-center text-sm text-muted">Illustration unavailable</div>
  const [dark, mid, light, cloth] = palette[art]
  const face = art === 'venom' ? '#211d2a' : light
  return <svg aria-hidden="true" viewBox={art === 'latveria' ? '0 55 400 250' : '0 0 400 400'} preserveAspectRatio="xMidYMid slice" className="absolute inset-0 size-full">
    <defs>
      <linearGradient id={`${id}-light`} x2="1" y2="1"><stop stopColor={mid}/><stop offset="1" stopColor={dark}/></linearGradient>
      <linearGradient id={`${id}-face`} x2=".85" y2=".65"><stop stopColor={face}/><stop offset=".48" stopColor={face}/><stop offset="1" stopColor={mid}/></linearGradient>
      <pattern id={`${id}-grain`} width="4" height="4" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".75" fill={dark}/></pattern>
    </defs>
    <path d="M0 0h400v400H0z" fill={`url(#${id}-light)`}/>
    <circle cx={art === 'latveria' ? 274 : 211} cy={art === 'latveria' ? 124 : 151} r="116" fill={light} opacity=".13"/>
    <g fill="none" stroke={light} opacity=".22"><circle cx="211" cy="151" r="124"/><path d="M0 83 400 38M0 112l400-45M0 344l400-139M0 358l400-133M35 0 0 323M386 0l-51 400"/></g>
    {art === 'latveria' ? <>
      <path d="m0 239 61-65 34 31 68-55 62 53 55-47 64 46 56-28v226H0Z" fill={mid}/>
      <path d="M0 275l90-30 53 13 56-45 76 12 125-31v206H0Z" fill={dark}/>
      <path d="M90 265v-50h16v-24l14-22 14 22v18h23v-28h15v-32l15-33 15 33v38h15v-64l17-30 17 30v66h22v-23l12-22 12 22v27h19v65z" fill={cloth} stroke={light} strokeWidth="1.5"/>
      <path d="M181 175h8m-8 16h8m41-51h7m-7 18h7m-7 23h7m-7 23h7m47-23h5M125 222h6" stroke={light} strokeWidth="2"/>
      <path d="m0 295 64-29 63 9 71-27 65 4 137-34v182H0Z" fill={dark}/>
      <path d="m52 311 191-46-42-8 106-21m-213 58 99-9 73-21" stroke={mid} strokeWidth="2" fill="none"/>
    </> : <>
      {art === 'surfer' && <path d="M21 389 380 25q-6 78-33 112L116 391z" fill={mid} stroke={light} strokeWidth="2" opacity=".85"/>}
      {(art === 'wanda' || art === 'wanda-film') && <path d="M104 152 127 69 193 34 248 54 287 103 299 231l31 119-85-38-88-8-77 35z" fill="#211019" stroke={mid} strokeWidth="3"/>}
      <path d="m24 400 31-61 41-26 52-19 23-47h63l24 48 48 16 62 41 23 48Z" fill={cloth} stroke={dark} strokeWidth="6"/>
      <path d="m49 391 60-52 49-27 39 26 57-29 62 29 29 55m-184-83 39 55 54-56" fill="none" stroke={mid} strokeWidth="3"/>
      <path d="m200 63 47 9 31 33 8 49-12 62-22 45-45 28-39-18-25-32-22-61 6-48 18-41z" fill={`url(#${id}-face)`} stroke={dark} strokeWidth="6"/>
      <path d="m207 78 41 12 28 34 6 39-17 64-23 32-34 25 14-28 11-51-12-45zM125 177l23 24 21 50 24 23-30-15-22-33z" fill={mid} opacity=".53"/>
      {art === 'venom' ? <>
        <path d="m128 139 26 18 43 24-13 10-22-3-20-17zm152-4-31 23-38 21 12 11 24-4 19-22z" fill={light}/>
        <path d="M145 201q57 35 128-11l-22 57-39 21-42-21Z" fill="#110e17" stroke={mid} strokeWidth="3"/>
        <path d="m153 208 16 21 6-13 12 21 7-15 14 17 6-17 13 13 4-16 12 8 2-17 13 7 6-17-5 32-12 11-13-7-6 13-16-8-10 13-10-13-10 3-8-10z" fill={light}/>
      </> : <>
        {art === 'reed' && <path d="m121 177-11-63 17-47 30-22 53-8 50 15 29 31 5 56-22 28-8-49-31-30-39-1-41 28-5 55z" fill="#303032" stroke={dark} strokeWidth="4"/>}
        {art === 'reed' && <path d="m112 130 15-38 24-13-13 59-1 47-16-12zm173-35 8 41-16 33-6-41z" fill="#aaa8a0"/>}
        {(art === 'wanda' || art === 'wanda-film') && <path d={art === 'wanda' ? 'm131 193-22-98 66 21 30-48 28 47 68-24-18 102-27-22 9-30-34 10-27-26-24 26-36-10 11 35z' : 'm136 177-19-68 49 16 40-41 35 39 48-17-14 70-19-14 10-25-36 11-25-26-22 26-36-11 11 26z'} fill={cloth} stroke={dark} strokeWidth="4"/>}
        <path d="m147 166 18-9 31 10-12 5-23-2zm77-1 24-10 16 6-17 9-18 1z" fill={dark}/>
        <path d="m170 164 13 4-12 2zm66 2 12-5v6z" fill={art === 'surfer' ? '#f4f5f2' : light}/>
        <path d="m206 161-7 51 20 3m-35 22 19-6 25 4m-38 9 25 2m-56-50 14 11m71 0 19-19" fill="none" stroke={dark} strokeWidth="2.5" opacity=".72"/>
        {art === 'reed' && <circle cx="203" cy="348" r="26" fill={dark} stroke={mid} strokeWidth="2"/>}
        {art === 'reed' && <path d="m209 333-15 18h19m-6-10v23" fill="none" stroke={light} strokeWidth="4"/>}
      </>}
    </>}
    <path d="M0 0h400v400H0z" fill={`url(#${id}-grain)`} opacity=".34"/>
  </svg>
}
