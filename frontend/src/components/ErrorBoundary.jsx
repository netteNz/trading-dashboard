import { Component } from "react";

export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;

    return (
      <div className="min-h-screen bg-surface-0 text-accent-red font-mono p-6 overflow-auto">
        <h1 className="text-sm font-bold mb-2">UI Render Error</h1>
        <pre className="text-xs bg-surface-1 border border-surface-3 rounded p-3 whitespace-pre-wrap break-words mb-4">
          {error?.message || String(error)}
          {error?.stack ? `\n\n${error.stack}` : ""}
        </pre>
        <button
          type="button"
          onClick={() => window.location.reload()}
          className="text-xs text-accent-cyan border border-surface-3 rounded px-3 py-1 hover:bg-surface-2"
        >
          Reload
        </button>
      </div>
    );
  }
}
