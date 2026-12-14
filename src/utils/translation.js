export const languageOptions = [
  "English",
  "Hindi",
  "Spanish",
  "French",
  "German",
  "Japanese",
];

export const tesseractLanguageMap = {
  English: "eng",
  Hindi: "hin",
  Spanish: "spa",
  French: "fra",
  German: "deu",
  Japanese: "jpn",
};

export const demoTranslations = {
  Hindi: "तकनीक लोगों को करीब लाती है, चाहे वे कहीं भी हों।",
  Spanish: "La tecnología acerca a las personas, estén donde estén.",
  French: "La technologie rapproche les gens, où qu'ils soient.",
  German: "Technologie bringt Menschen näher zusammen, egal wo sie sind.",
  Japanese: "テクノロジーは、どこにいても人々を近づけます。",
  English: "Technology brings people closer, no matter where they are.",
};

const DEMO_SAMPLE_INPUT =
  "Technology brings people closer, no matter where they are.";

/**
 * Existing synchronous demo translation logic used by Text Translation.
 */
export function translateDemoText(input, sourceLanguage, targetLanguage) {
  if (sourceLanguage === targetLanguage) {
    return input;
  }

  if (sourceLanguage === "English") {
    return (
      demoTranslations[targetLanguage] ||
      "Demo translation is not available for this language pair."
    );
  }

  return "Demo translation is not available for this language pair.";
}

/**
 * Translates OCR-detected text through configured API, browser Translator API,
 * or the app's honest demo/glossary layer without fabricating AI results.
 */
export async function translateDetectedText({
  text,
  sourceLanguage,
  targetLanguage,
  glossary = [],
  signal,
}) {
  const cleanText = text.trim();

  if (!cleanText) {
    return {
      translatedText: "",
      status: "empty",
      engineLabel: "AWAITING TEXT",
      isDemo: true,
      note: "",
    };
  }

  if (sourceLanguage === targetLanguage) {
    return {
      translatedText: cleanText,
      status: "same-language",
      engineLabel: "SAME LANGUAGE",
      isDemo: false,
      note: `Source and target are both ${sourceLanguage}. Showing detected text.`,
    };
  }

  // 1. Optional backend translation endpoint via Vite env var
  const apiUrl = import.meta.env.VITE_TRANSLATE_API_URL;
  if (apiUrl) {
    const response = await fetch(apiUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        text: cleanText,
        sourceLanguage,
        targetLanguage,
      }),
      signal,
    });

    if (!response.ok) {
      throw new Error(`Translation API returned ${response.status}`);
    }

    const payload = await response.json();
    const translated = payload.translatedText || payload.translation || "";
    if (!translated) {
      throw new Error("Translation API returned an empty translation.");
    }

    return {
      translatedText: translated,
      status: "api",
      engineLabel: "OMNILANG API",
      isDemo: false,
      note: "Translated by connected translation API.",
    };
  }

  // 2. Built-in browser On-Device Translator API (Chrome Translator API if available)
  const langCodes = {
    English: "en",
    Hindi: "hi",
    Spanish: "es",
    French: "fr",
    German: "de",
    Japanese: "ja",
  };

  if (typeof window !== "undefined" && "Translator" in window) {
    try {
      const availability = await window.Translator.availability({
        sourceLanguage: langCodes[sourceLanguage],
        targetLanguage: langCodes[targetLanguage],
      });

      if (availability && availability !== "unavailable") {
        const translator = await window.Translator.create({
          sourceLanguage: langCodes[sourceLanguage],
          targetLanguage: langCodes[targetLanguage],
        });
        const translated = await translator.translate(cleanText);
        if (translated) {
          return {
            translatedText: translated,
            status: "on-device-ai",
            engineLabel: "ON-DEVICE AI",
            isDemo: false,
            note: "Translated using the browser's on-device Translator API.",
          };
        }
      }
    } catch {
      // Fall through cleanly to the app's demo/glossary layer
    }
  }

  // 3. Existing demo sample match
  if (
    sourceLanguage === "English" &&
    cleanText.toLowerCase() === DEMO_SAMPLE_INPUT.toLowerCase() &&
    demoTranslations[targetLanguage]
  ) {
    return {
      translatedText: demoTranslations[targetLanguage],
      status: "demo-sample",
      engineLabel: "OMNILANG DEMO",
      isDemo: true,
      note: "Matched built-in demo sample phrase (frontend demo mode).",
    };
  }

  // 4. Saved glossary match (exact phrase or word-level matches for targetLanguage)
  const targetGlossary = glossary.filter(
    (entry) => entry.language === targetLanguage && entry.term && entry.meaning
  );

  const exactGlossaryMatch = targetGlossary.find(
    (entry) => entry.term.trim().toLowerCase() === cleanText.toLowerCase()
  );

  if (exactGlossaryMatch) {
    return {
      translatedText: exactGlossaryMatch.meaning,
      status: "glossary",
      engineLabel: "GLOSSARY DEMO",
      isDemo: true,
      note: `Matched saved glossary term for ${targetLanguage} (demo mode).`,
    };
  }

  const matchedTerms = targetGlossary.filter((entry) =>
    cleanText.toLowerCase().includes(entry.term.trim().toLowerCase())
  );

  if (matchedTerms.length > 0) {
    const summary = matchedTerms
      .map((entry) => `${entry.term} → ${entry.meaning}`)
      .join("\n");

    return {
      translatedText: summary,
      status: "glossary-partial",
      engineLabel: "GLOSSARY MATCHES",
      isDemo: true,
      note: "No live AI translation backend is connected; showing matching terms from My Glossary.",
    };
  }

  // 5. Honest fallback: do NOT pretend demo translations are real AI translations
  return {
    translatedText: "",
    status: "demo-unavailable",
    engineLabel: "DEMO MODE — NO AI API",
    isDemo: true,
    note: `Real-time AI translation from ${sourceLanguage} to ${targetLanguage} requires a connected translation backend (VITE_TRANSLATE_API_URL) or browser Translator API. OCR text was captured accurately above and can be sent to Text Translation or added to My Glossary.`,
  };
}
