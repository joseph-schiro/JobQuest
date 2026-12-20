// Mumblewick the Mostly Wise: the face of everything the AI does. Short lines, never pushy.
// Chatter level is per browser: "lots" (greets you, quips when idle), "some" (only while working), "quiet" (no bubbles).

export type WizardMood = 'idle' | 'casting' | 'thinking' | 'happy' | 'oops'
export type Chatter = 'lots' | 'some' | 'quiet'
export type WizardTask = 'brief' | 'letter' | 'forge' | 'boss' | 'raven' | 'path' | 'analyze' | 'squire' | 'scan' | 'check' | 'fit' | 'generic'

export const WIZARD_NAME = 'Mumblewick'
export const WIZARD_TITLE = 'Mumblewick the Mostly Wise'

const pick = <T,>(xs: T[]) => xs[Math.floor(Math.random() * xs.length)]

const WORKING: Record<WizardTask, string[]> = {
  brief: ['Squinting at the fine print… some of it is very fine.', 'Boiling this posting down. It’s mostly steam.', 'Reading every word so you don’t have to.'],
  letter: ['Dipping the quill in the good ink…', 'Composing. Quietly. With great dignity.', 'Writing a letter that sounds like you on a good day.'],
  forge: ['Re-forging your resume. Only true things, I promise.', 'Hammering out the most relevant bits…', 'Polishing. No embellishing. Wizard’s honor.'],
  boss: ['Summoning an interviewer. A friendly one. Mostly.', 'Conjuring the questions they’re likely to ask…'],
  raven: ['Training a raven. He’s stubborn, but punctual.', 'Drafting a polite little nudge…'],
  path: ['Consulting the stars, the maps, and one slightly wrong map…', 'Charting a road from here to there. With snacks.', 'Looking for the stepping stones. There are always stepping stones.'],
  analyze: ['Reading your resume. Twice. I’m thorough, not slow.', 'Rolling your stats. No dice were harmed.', 'Measuring your years in the trade… properly this time.'],
  squire: ['Briefing the Squire on your answers…', 'Handing the Squire your notes. He does the typing; I do the thinking.'],
  scan: ['Peering into the crystal job board…', 'Scouting the realm for quests.'],
  check: ['Checking whether this company is real or just very convincing.', 'Sniffing for scams. I have a very good nose.'],
  fit: ['Weighing this job against your character sheet…'],
  generic: ['Working a little magic…', 'One moment. Wizarding in progress.'],
}
const DONE = ['Done! And only one minor explosion.', 'Ta-da! (Polite applause is welcome.)', 'There. Wizardry, but make it practical.', 'All finished. My hat is very proud of us.']
const OOPS = ['Hmm. That spell fizzled. Let’s try again.', 'Well, that went sideways. Not your fault. Probably the moon.', 'Something sputtered. Even wizards misplace their spectacles.']
const GREET_MORNING = ['Good morning! The kettle and I have been expecting you.', 'Morning! I saved you the comfy chair.']
const GREET = ['Ah, there you are. I was just alphabetizing my socks.', 'Welcome back! The quests missed you. So did I, a little.', 'Hello again. Shall we find you something wonderful?']
const QUIPS = [
  'A good resume is like a good spell: short, specific, and said with confidence.',
  'Rest days count. Even dragons nap.',
  'Ten thoughtful applications beat a hundred hasty ones. I’ve done the math. Twice.',
  'If a recruiter asks you to buy equipment with a gift card, that’s not a job, that’s a goblin.',
  'Interviewers are people too. Mostly nervous ones.',
  'You don’t need every requirement on the list. Nobody has every requirement on the list.',
  'Follow up after a week. Politely. Like a cat who wants dinner.',
  'Your next role doesn’t have to be your last one. Paths bend.',
  'Poke me again and I’ll pretend to be busy.',
]

export const wizardLine = {
  working: (task: WizardTask = 'generic') => pick(WORKING[task] ?? WORKING.generic),
  done: () => pick(DONE),
  oops: () => pick(OOPS),
  greet: () => pick(new Date().getHours() < 12 ? [...GREET_MORNING, ...GREET] : GREET),
  quip: () => pick(QUIPS),
}

const KEY = 'jq-wizard-chatter'
const subscribers = new Set<(c: Chatter) => void>()

export function getChatter(): Chatter {
  try {
    const v = localStorage.getItem(KEY)
    return v === 'lots' || v === 'quiet' ? v : 'some'
  } catch {
    return 'some'
  }
}

export function setChatter(c: Chatter) {
  try {
    localStorage.setItem(KEY, c)
  } catch {
    /* private mode */
  }
  subscribers.forEach((s) => s(c))
}

export function onChatterChange(fn: (c: Chatter) => void) {
  subscribers.add(fn)
  return () => {
    subscribers.delete(fn)
  }
}

/** Which wizard task a backend progress line is about (the scanner and analysis report plain sentences). */
export function taskFor(line: string | null | undefined): WizardTask {
  const t = (line || '').toLowerCase()
  if (t.includes('fine print') || t.includes('brief')) return 'brief'
  if (t.includes('investigating') || t.includes('legit')) return 'check'
  if (t.includes('sizing up')) return 'fit'
  if (t.includes('searching') || t.includes('ready to search') || t.includes('sorting new jobs') || t.includes('scan')) return 'scan'
  if (t.includes('resume') || t.includes('stats') || t.includes('guild')) return 'analyze'
  return 'generic'
}
