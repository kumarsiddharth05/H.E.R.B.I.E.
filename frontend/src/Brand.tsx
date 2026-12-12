import styles from "./workspace.module.css";

export function Wordmark({ hero = false }: { hero?: boolean }) {
  return (
    <svg role="img" aria-label="HERBIE" viewBox="0 0 252 105" width="252" height="105" className={hero ? styles.heroWordmark : styles.wordmarkArt}>
      <rect width="252" height="105" fill="#dc202d"/>
      <g fill="#fff8f5" fillRule="evenodd" transform="translate(5 5) scale(1.017 .87)">
        <path d="M11 12h16v34h6V12h16v86H33V62h-6v36H11z"/>
        <path d="M51 12h34v16H67v17h15v16H67v21h18v16H51z"/>
        <path d="M87 12h18c15 0 24 10 24 28 0 11-3 19-10 24l10 34h-17l-8-29h-1v29H87zm16 16v26h1c6 0 9-4 9-13s-3-13-9-13z"/>
        <path d="M131 12h19c14 0 21 9 21 23 0 9-3 15-8 18 6 3 9 10 9 20 0 16-8 25-22 25h-19zm16 16v17h2c4 0 6-3 6-9s-2-8-6-8zm0 33v21h2c5 0 7-3 7-11 0-7-2-10-7-10z"/>
        <path d="M174 12h17v86h-17z"/>
        <path d="M193 12h34v16h-18v17h15v16h-15v21h18v16h-34z"/>
      </g>
    </svg>
  )
}
export function RobotMark() {
  return <span className={styles.robotMark}><svg width="23" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 2v4M5 8l3-3h8l3 3 2 8-4 4H7l-4-4zM6 12h12v4H6z" stroke="currentColor" strokeWidth="1.5"/><path d="M9 12v4m6-4v4M1 11v5m22-5v5" stroke="currentColor" strokeWidth="1.5"/></svg></span>
}
