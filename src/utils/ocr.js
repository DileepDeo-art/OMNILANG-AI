import { createWorker } from "tesseract.js";
import { tesseractLanguageMap } from "./translation";

/**
 * Manages a reusable Tesseract.js OCR worker so repeated camera snapshots
 * stay responsive without leaking WASM worker instances.
 */
export class CameraOcrEngine {
  constructor() {
    this.worker = null;
    this.activeLang = null;
  }

  async recognize(imageSource, languageName, onProgress) {
    const tessLang = tesseractLanguageMap[languageName] || "eng";

    if (!this.worker || this.activeLang !== tessLang) {
      await this.terminate();
      onProgress?.({ status: "Initializing OCR engine...", progress: 0.08 });

      this.worker = await createWorker(tessLang, 1, {
        logger: (message) => {
          if (typeof message?.progress === "number") {
            const label = message.status
              ? message.status.replace(/_/g, " ")
              : "Recognizing text";
            onProgress?.({
              status: `${label.charAt(0).toUpperCase()}${label.slice(1)}...`,
              progress: message.progress,
            });
          }
        },
      });
      this.activeLang = tessLang;
    }

    onProgress?.({ status: "Recognizing text...", progress: 0.25 });
    const result = await this.worker.recognize(imageSource);

    return {
      text: (result?.data?.text || "").trim(),
      confidence:
        typeof result?.data?.confidence === "number"
          ? Math.round(result.data.confidence)
          : null,
    };
  }

  async terminate() {
    if (this.worker) {
      const current = this.worker;
      this.worker = null;
      this.activeLang = null;
      try {
        await current.terminate();
      } catch {
        // Ignore worker teardown errors during unmount
      }
    }
  }
}
