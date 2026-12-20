// Bramble, the job scout: the hound who does the searching. You can tell him what's off about the jobs he
// brings back (see components/Scout.tsx and services/scout.py). Open his chat from anywhere with openScout().

export const SCOUT_NAME = 'Bramble'

export type ScoutJobRef = { id: number; title: string; company?: string }
type OpenRequest = { job?: ScoutJobRef | null; text?: string }

const subscribers = new Set<(r: OpenRequest) => void>()

/** Open the chat with Bramble, optionally about one job (he'll see its requirements). */
export function openScout(request: OpenRequest = {}) {
  subscribers.forEach((s) => s(request))
}

export function onOpenScout(fn: (r: OpenRequest) => void) {
  subscribers.add(fn)
  return () => {
    subscribers.delete(fn)
  }
}

export const SCOUT_INTRO =
  'Hi, I’m Bramble! I go out and sniff out jobs for you. If I bring back the wrong kind, tell me what’s off, like “too much experience” or “no COBOL”, and I’ll remember it on every search.'

/** One tap to start a sentence; they can add details before sending. */
export const QUICK_ASKS: { label: string; text: string }[] = [
  { label: 'Too much experience', text: 'Some of these ask for too much experience.' },
  { label: 'Skills I don’t have', text: 'Some of these need skills I don’t have, like ' },
  { label: 'Wrong kind of work', text: 'These aren’t the kind of jobs I want. I’d rather ' },
  { label: 'Pay is too low', text: 'The pay is too low. I need at least ' },
  { label: 'Too far away', text: 'Some of these are too far away. ' },
]

/** Is the scanner out searching (Bramble's job), rather than the AI reviewing jobs (Mumblewick's)? */
export function isSearching(doing: string | null | undefined) {
  return !!doing && /^(searching|getting ready to search|sorting new jobs)/i.test(doing)
}
