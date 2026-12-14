import { useMemo } from "react";
import { ArrowRight, Volume2 } from "lucide-react";
import { languageOptions } from "../../utils/translation";

export default function VoiceLanguageSelector({
  languages = languageOptions,
  sourceLanguage,
  setSourceLanguage,
  targetLanguage,
  setTargetLanguage,
  voices = [],
  selectedVoice,
  setSelectedVoice,
  disabled = false,
}) {
  const sourceOptions = useMemo(() => {
    const concrete = languages.filter((item) => item !== "Auto Detect");
    return ["Auto Detect", ...concrete];
  }, [languages]);

  const targetOptions = useMemo(
    () => languages.filter((item) => item !== "Auto Detect"),
    [languages]
  );

  const availableVoices = useMemo(
    () => voices.filter((voice) => voice.language === targetLanguage),
    [targetLanguage, voices]
  );

  const swapLanguages = () => {
    if (sourceLanguage === "Auto Detect" || disabled) return;
    setSourceLanguage(targetLanguage);
    setTargetLanguage(sourceLanguage);
  };

  return (
    <div className="voice-selector-wrap">
      <div className="translation-toolbar voice-language-toolbar">
        <div className="language-select">
          <label htmlFor="voice-source-lang">FROM</label>
          <select
            id="voice-source-lang"
            value={sourceLanguage}
            onChange={(e) => setSourceLanguage(e.target.value)}
            disabled={disabled}
          >
            {sourceOptions.map((lang) => (
              <option key={lang}>{lang}</option>
            ))}
          </select>
        </div>

        <button
          type="button"
          className="swap-languages"
          onClick={swapLanguages}
          disabled={disabled || sourceLanguage === "Auto Detect"}
          title={
            sourceLanguage === "Auto Detect"
              ? "Cannot swap while Auto Detect is selected"
              : "Swap languages"
          }
        >
          <ArrowRight size={17} />
        </button>

        <div className="language-select">
          <label htmlFor="voice-target-lang">TO</label>
          <select
            id="voice-target-lang"
            value={targetLanguage}
            onChange={(e) => setTargetLanguage(e.target.value)}
            disabled={disabled}
          >
            {targetOptions.map((lang) => (
              <option key={lang}>{lang}</option>
            ))}
          </select>
        </div>
      </div>

      {availableVoices.length > 0 && (
        <div className="voice-speaker-select">
          <label htmlFor="voice-tts-select">
            <Volume2 size={14} />
            OUTPUT VOICE
          </label>
          <select
            id="voice-tts-select"
            value={selectedVoice}
            onChange={(e) => setSelectedVoice(e.target.value)}
            disabled={disabled}
          >
            {availableVoices.map((voice) => (
              <option key={voice.id} value={voice.id}>
                {voice.name} ({voice.gender})
              </option>
            ))}
          </select>
        </div>
      )}
    </div>
  );
}
