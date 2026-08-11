export interface LogEntry {
  id: string;
  timestamp: string;
  message: string;
}

export function EventLog({ entries }: { entries: LogEntry[] }) {
  return (
    <div className="event-log">
      {entries.length === 0 && <p className="empty-state">No events yet.</p>}
      <ul>
        {entries
          .slice()
          .reverse()
          .map((entry) => (
            <li key={entry.id}>
              <span className="event-time">{new Date(entry.timestamp).toLocaleTimeString()}</span>{" "}
              {entry.message}
            </li>
          ))}
      </ul>
    </div>
  );
}
