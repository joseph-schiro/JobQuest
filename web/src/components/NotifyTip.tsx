import { useState } from 'react'
import { askToNotify, canNotify } from '../notify'
import { Icon } from './Icon'

const KEY = 'jq-notify-tip'

function shouldShow() {
  if (!canNotify() || Notification.permission !== 'default') return false
  try {
    return !localStorage.getItem(KEY)
  } catch {
    return false
  }
}

/** On a shared JobQuest there's no tray to pop up from: offer browser notifications once (browsers only ask after a click). */
export function NotifyTip() {
  const [show, setShow] = useState(shouldShow)
  if (!show) return null
  const done = () => {
    try {
      localStorage.setItem(KEY, '1')
    } catch {
      /* private mode */
    }
    setShow(false)
  }
  return (
    <div className="homescreen-tip" role="note">
      <Icon name="bell" size={18} />
      <span>
        <b>Want a ping when a good job turns up?</b> JobQuest can tell you, even while this tab is in the background.
      </span>
      <button
        className="btn sm"
        onClick={async () => {
          await askToNotify()
          done()
        }}
      >
        Turn on
      </button>
      <button className="btn sm ghost" onClick={done}>
        No thanks
      </button>
    </div>
  )
}
