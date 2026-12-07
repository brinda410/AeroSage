export interface VoicePrefs {
  speakAnswers: boolean;
  autoSend: boolean;
  rate: number;
}

const KEY = "aerosage.voice";
const DEFAULTS: VoicePrefs = { speakAnswers: true, autoSend: true, rate: 1 };

export function getVoicePrefs(): VoicePrefs {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
  } catch {
    return DEFAULTS;
  }
}

export function setVoicePrefs(p: VoicePrefs) {
  localStorage.setItem(KEY, JSON.stringify(p));
}
