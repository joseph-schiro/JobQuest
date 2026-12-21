import { useState } from 'react'
import { Icon } from './Icon'

const KEY = 'jq-homescreen-tip'

function shouldShow() {
  try {
    if (localStorage.getItem(KEY)) return false
  } catch {
    return false
  }
  const phone = window.matchMedia?.('(pointer: coarse)').matches && window.innerWidth < 760
  const installed = window.matchMedia?.('(display-mode: standalone)').matches || (navigator as Navigator & { standalone?: boolean }).standalone
  return Boolean(phone && !installed)
}

/** On a phone, a shared JobQuest works best from the home screen: one tap, full screen, like an app. Shown once. */
export function HomeScreenTip() {
  const [show, setShow] = useState(shouldShow)
  if (!show) return null
  const iphone = /iPhone|iPad|iPod/i.test(navigator.userAgent)
  const dismiss = () => {
    try {
      localStorage.setItem(KEY, '1')
    } catch {
      /* private mode: it just shows again next time */
    }
    setShow(false)
  }
  return (
    <div className="homescreen-tip" role="note">
      <Icon name="home" size={18} />
      <span>
        <b>Put JobQuest on your home screen</b>
        {iphone
          ? ' to open it like an app: tap the Share button at the bottom of Safari, then “Add to Home Screen”.'
          : ' to open it like an app: open your browser’s menu (⋮), then “Add to Home screen” or “Install app”.'}
      </span>
      <button className="btn sm ghost" onClick={dismiss}>
        Got it
      </button>
    </div>
  )
}
