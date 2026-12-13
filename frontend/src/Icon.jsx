const paths = {
  plus: 'M12 4v16M4 12h16',
  dots: 'M5 12h.1M12 12h.1M19 12h.1',
  edit: 'M4 16L16 4l4 4L8 20l-5 1z M13 7l4 4',
  photo: 'M3 4h18v16H3z M3 17l6-6 5 5 3-3 4 4 M16 9h.1',
  trash: 'M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
  sold: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M5 19 19 5',
  eye: 'M2 12Q12 -3 22 12Q12 27 2 12Z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  hidden: 'M3 3l18 18 M9 5.5C14 4 19 7 22 12l-3 4 M5 8l-3 4q6 9 14 6 M10 10a3 3 0 0 0 4 4',
  logout: 'M10 4H4v16h6 M10 12h11m-5-5 5 5-5 5',
  clock: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l4 2',
  share: 'M9 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0 M21 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0 M21 19a3 3 0 1 1-6 0 3 3 0 1 1 6 0 M9 10.5l6-4 M9 13.5l6 4',
  search: 'M20 20l-5-5 M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0',
  pin: 'M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0 M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  calendar: 'M4 5h16v16H4z M8 3v4m8-4v4M4 10h16',
  arrow: 'M5 12h14m-6-6 6 6-6 6',
  next: 'M6 18 18 6M6 6h12v12',
  down: 'M6 9l6 6 6-6',
  close: 'M6 6l12 12M18 6 6 18',
  filter: 'M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  All: 'M2 5h20v5a2 2 0 0 0 0 4v5H2v-5a2 2 0 0 0 0-4z M15 6v2m0 3v2m0 3v2',
  Music: 'M9 18V6l11-3v12M9 18a3 3 0 1 1-3-3h3m11 0a3 3 0 1 1-3-3h3',
  Comedy: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M8 14q4 6 8 0 M9 9h.1m5.9 0h.1',
  Sports: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 7l5 4-2 5H9l-2-5z M12 2v5M3 9l4 2m10 0 4-2M9 16l-3 4m9-4 3 4',
  Theatre: 'M3 4q9 5 18 0v6q0 9-9 12Q3 19 3 10z M7 10l2 1m6 0 2-1M9 15q3 3 6 0',
  Workshops: 'M1 9l11-6 11 6-11 6zM5 12v5q7 6 14 0v-5m3-2v7',
  Tech: 'M7 6l-6 6 6 6m10-12 6 6-6 6M14 3l-4 18',
}

export default function Icon({ name, size = 20 }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth={name === 'dots' ? 3.5 : 1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={paths[name] || paths.All} />
  </svg>
}
