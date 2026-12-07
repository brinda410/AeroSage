import { useEffect, useState } from "react";
import { api } from "../../lib/api";
import { getThemePref, setThemePref, type ThemePref } from "../../lib/theme";
import { getVoicePrefs, setVoicePrefs, type VoicePrefs } from "./voicePrefs";

export function Settings() {
  const [theme, setTheme] = useState<ThemePref>(getThemePref());
  const [voice, setVoice] = useState<VoicePrefs>(getVoicePrefs());
  const [health, setHealth] = useState<string>("checking");

  useEffect(() => { api.health().then((h) => setHealth(`database ${h.database}`)).catch((e) => setHealth(e.message)); }, []);
  useEffect(() => setVoicePrefs(voice), [voice]);

  const stt = "SpeechRecognition" in window || "webkitSpeechRecognition" in window;
  const tts = "speechSynthesis" in window;

  return (
    <div className="page-layout settings">
      <header className="col-head"><div><div className="label">System settings</div><h1 className="display h1">Settings</h1></div></header>

      <section className="panel settings-block">
        <h2 className="label">Appearance</h2>
        <div role="radiogroup" aria-label="Theme" className="segmented">
          {(["system", "dark", "light"] as ThemePref[]).map((t) => (
            <button key={t} role="radio" aria-checked={theme === t} className={`btn ${theme === t ? "btn-primary" : ""}`}
              onClick={() => { setTheme(t); setThemePref(t); }}>{t[0].toUpperCase() + t.slice(1)}</button>
          ))}
        </div>
      </section>

      <section className="panel settings-block">
        <h2 className="label">Voice</h2>
        <p className="mono faint">speech input {stt ? "available" : "not supported in this browser"} · speech output {tts ? "available" : "not supported"}</p>
        <label className="check"><input type="checkbox" checked={voice.speakAnswers} onChange={(e) => setVoice({ ...voice, speakAnswers: e.target.checked })} /> Read answers aloud</label>
        <label className="check"><input type="checkbox" checked={voice.autoSend} onChange={(e) => setVoice({ ...voice, autoSend: e.target.checked })} /> Send automatically when I stop speaking</label>
        <label className="field">
          <span className="label">Speech rate {voice.rate.toFixed(1)}×</span>
          <input type="range" min={0.7} max={1.5} step={0.1} value={voice.rate} onChange={(e) => setVoice({ ...voice, rate: Number(e.target.value) })} />
        </label>
      </section>

      <section className="panel settings-block">
        <h2 className="label">System</h2>
        <p className="mono">{health}</p>
        <p className="muted">Answers are research support drawn from the indexed documents. They are not maintenance instructions or regulatory approval.</p>
      </section>
    </div>
  );
}
