import { Component, type ErrorInfo, type ReactNode } from 'react'
import { reportClientError } from '../api'

type State = { error: Error | null }

/** Shows a readable error instead of a blank page, and records the details in jobquest.log. */
export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    reportClientError('render', error.message, `${error.stack ?? ''}\n\nComponent stack:${info.componentStack ?? ''}`)
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    return (
      <div className="panel crash">
        <h2>Something broke on this screen</h2>
        <p className="muted">
          That's a bug in JobQuest, not something you did. The details were saved to JobQuest's log file
          (<code>%LOCALAPPDATA%\JobQuest\jobquest.log</code>).
        </p>
        <pre className="crash-detail">{error.message}</pre>
        <div className="row">
          <button className="btn primary" onClick={() => window.location.reload()}>
            Reload
          </button>
          <button className="btn" onClick={() => this.setState({ error: null })}>
            Try to continue
          </button>
        </div>
      </div>
    )
  }
}
