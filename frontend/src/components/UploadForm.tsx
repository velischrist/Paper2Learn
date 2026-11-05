import { FormEvent, useState } from "react";
import { createSession, Session } from "../api";

const MAX_BYTES = 20 * 1024 * 1024;

export default function UploadForm({ onCreated }: { onCreated: (s: Session) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [background, setBackground] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!file) return;
    if (file.size > MAX_BYTES) {
      setError("This PDF is larger than the 20 MB limit.");
      return;
    }
    setUploading(true);
    setError(null);
    try {
      onCreated(await createSession(file, background));
    } catch (failure) {
      setError((failure as Error).message);
      setUploading(false);
    }
  };

  return (
    <main className="upload">
      <h1>Learn a research paper</h1>
      <p className="lede">
        Upload a paper to get a plain-language summary, the terms you need, and a map of its
        argument.
      </p>
      <form onSubmit={submit}>
        <label htmlFor="paper">Research paper</label>
        <input
          id="paper"
          type="file"
          accept="application/pdf,.pdf"
          required
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
        />
        <p className="hint">A PDF with selectable text, up to 30 pages and 20 MB.</p>

        <label htmlFor="background">Your background (optional)</label>
        <textarea
          id="background"
          rows={3}
          maxLength={1000}
          placeholder="For example: I know basic statistics but no biology."
          value={background}
          onChange={(event) => setBackground(event.target.value)}
        />

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button className="primary" type="submit" disabled={!file || uploading}>
          {uploading ? "Uploading…" : "Create my guide"}
        </button>
      </form>
      <p className="hint privacy">
        Your paper, background, and messages are sent to OpenRouter and its model providers to
        generate content. They are also saved on the computer running this app, along with your
        quiz answers and any feedback.
      </p>
    </main>
  );
}
