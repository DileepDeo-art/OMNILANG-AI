"""
Curated, human-verified benchmark datasets for OMNILANG AI evaluation.

Reference translations are kept completely separate from model predictions and
user translation history. Language directions not present in
language_service.SUPPORTED_LANGUAGES (e.g. Hindi -> Bengali, Hindi -> Tamil)
are documented honestly as unsupported rather than faked.
"""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class TranslationBenchmarkCase:
    case_id: str
    category: str
    length_bucket: str  # short | medium | long
    source_language: str
    target_language: str
    input_text: str
    reference_text: str
    notes: str = ""


@dataclass(frozen=True)
class LanguageDetectionBenchmarkCase:
    case_id: str
    category: str
    expected_language: str
    input_text: str
    is_code_switched: bool = False
    notes: str = ""


@dataclass(frozen=True)
class TtsBenchmarkCase:
    case_id: str
    language: str
    voice_id: str | None
    text: str
    category: str = "standard"


UNSUPPORTED_LANGUAGE_DIRECTIONS: list[dict[str, str]] = [
    {
        "pair": "Hindi → Bengali",
        "reason": "Bengali (bn) is not configured in language_service.SUPPORTED_LANGUAGES.",
    },
    {
        "pair": "Hindi → Tamil",
        "reason": "Tamil (ta) is not configured in language_service.SUPPORTED_LANGUAGES.",
    },
]

STT_BENCHMARK_CONDITIONS: list[dict[str, str]] = [
    {"id": "clear", "label": "Clear Studio Speech", "description": "Clean close-mic speech with minimal ambient noise."},
    {"id": "fast", "label": "Fast Speaking Speed", "description": "Rapid conversational cadence (>160 WPM)."},
    {"id": "accented", "label": "Regional / Non-Native Accent", "description": "Distinct phonological variations and stress patterns."},
    {"id": "noisy", "label": "Background Noise", "description": "Ambient office, street, or cafe noise interference."},
    {"id": "short", "label": "Short Utterance (< 3s)", "description": "Brief commands, names, or single-clause phrases."},
    {"id": "long", "label": "Long Recording (20s+)", "description": "Multi-sentence spoken paragraph testing context stability."},
]


_LONG_PARAGRAPH_EN = (
    "Modern multilingual communication platforms must balance translation speed with semantic fidelity. "
    "When an international team collaborates across continents, minor errors in punctuation, verb tense, "
    "or technical vocabulary can completely change the meaning of a product specification or medical "
    "instruction. Therefore, reliable engineering teams never assume a single automated metric tells "
    "the whole story. Instead, they measure latency percentiles under realistic concurrency, track error "
    "rates separately from model quality, and pair automated benchmarks with periodic review by fluent "
    "native speakers who can judge tone, cultural appropriateness, and domain accuracy."
)

_LONG_PARAGRAPH_HI = (
    "आधुनिक बहुभाषी संचार मंचों को अनुवाद की गति और अर्थ की सटीकता के बीच संतुलन बनाए रखना चाहिए। "
    "जब एक अंतरराष्ट्रीय टीम विभिन्न महाद्वीपों में मिलकर काम करती है, तो विराम चिह्नों, क्रिया के काल "
    "या तकनीकी शब्दावली में छोटी-सी त्रुटि भी किसी उत्पाद विनिर्देश या चिकित्सा निर्देश का पूरा अर्थ बदल सकती है। "
    "इसलिए, विश्वसनीय इंजीनियरिंग टीमें कभी यह मानकर नहीं चलतीं कि कोई एक स्वचालित मापदंड पूरी कहानी बताता है। "
    "इसके बजाय, वे वास्तविक समवर्ती भार के तहत विलंबता प्रतिशतक मापती हैं, मॉडल की गुणवत्ता से अलग त्रुटि दर को "
    "ट्रैक करती हैं, और स्वचालित बेंचमार्क को धाराप्रवाह मूल वक्ताओं की नियमित समीक्षा के साथ जोड़ती हैं जो लहजे, "
    "सांस्कृतिक उपयुक्तता और विषय-क्षेत्र की सटीकता का मूल्यांकन कर सकें।"
)

_LONG_PARAGRAPH_ES = (
    "Las plataformas modernas de comunicación multilingüe deben equilibrar la velocidad de traducción con la fidelidad semántica. "
    "Cuando un equipo internacional colabora entre continentes, pequeños errores en la puntuación, el tiempo verbal o el "
    "vocabulario técnico pueden cambiar por completo el significado de una especificación de producto o una instrucción médica. "
    "Por lo tanto, los equipos de ingeniería confiables nunca asumen que una sola métrica automatizada cuenta toda la historia. "
    "En su lugar, miden percentiles de latencia bajo concurrencia realista, registran las tasas de error por separado de la "
    "calidad del modelo y combinan pruebas automatizadas con revisiones periódicas de hablantes nativos competentes que puedan "
    "juzgar el tono, la adecuación cultural y la precisión del dominio."
)


TRANSLATION_BENCHMARK_CASES: list[TranslationBenchmarkCase] = [
    # --- English -> Hindi ---
    TranslationBenchmarkCase(
        case_id="tr_en_hi_everyday",
        category="everyday",
        length_bucket="short",
        source_language="English",
        target_language="Hindi",
        input_text="Good morning, please let me know when the train arrives at the station.",
        reference_text="सुप्रभात, कृपया मुझे बताएं कि ट्रेन स्टेशन पर कब पहुँचेगी।",
    ),
    TranslationBenchmarkCase(
        case_id="tr_en_hi_question",
        category="question",
        length_bucket="short",
        source_language="English",
        target_language="Hindi",
        input_text="Could you explain why the deployment failed during the database migration?",
        reference_text="क्या आप समझा सकते हैं कि डेटाबेस माइग्रेशन के दौरान डिप्लॉयमेंट क्यों विफल हो गया?",
    ),
    TranslationBenchmarkCase(
        case_id="tr_en_hi_formal",
        category="formal",
        length_bucket="short",
        source_language="English",
        target_language="Hindi",
        input_text="We respectfully request your confirmation before Friday afternoon.",
        reference_text="हम शुक्रवार दोपहर से पहले आपकी पुष्टि का सादर अनुरोध करते हैं।",
    ),
    TranslationBenchmarkCase(
        case_id="tr_en_hi_informal",
        category="informal",
        length_bucket="short",
        source_language="English",
        target_language="Hindi",
        input_text="Hey, grab a coffee and ping me once you are online!",
        reference_text="अरे, कॉफी ले लो और ऑनलाइन आते ही मुझे मैसेज कर देना!",
    ),
    TranslationBenchmarkCase(
        case_id="tr_en_hi_idiom",
        category="idiom",
        length_bucket="short",
        source_language="English",
        target_language="Hindi",
        input_text="We only see an eclipse like that once in a blue moon.",
        reference_text="हम ऐसा ग्रहण बहुत ही कम कभी-कभार देखते हैं।",
        notes="Idiom test: literal translation of 'blue moon' fails.",
    ),
    TranslationBenchmarkCase(
        case_id="tr_en_hi_ambiguous",
        category="ambiguous",
        length_bucket="short",
        source_language="English",
        target_language="Hindi",
        input_text="I saw the engineer with the telescope near the rooftop antenna.",
        reference_text="मैंने छत के एंटीना के पास दूरबीन लिए हुए इंजीनियर को देखा।",
        notes="Prepositional attachment ambiguity ('with the telescope').",
    ),
    TranslationBenchmarkCase(
        case_id="tr_en_hi_technical_medium",
        category="technical",
        length_bucket="medium",
        source_language="English",
        target_language="Hindi",
        input_text=(
            "To reduce tail latency under high traffic, the API gateway uses asynchronous connection "
            "pooling, Redis caching with normalized keys, and strict rate limiting per authenticated user."
        ),
        reference_text=(
            "उच्च ट्रैफ़िक के दौरान अंतिम विलंबता को कम करने के लिए, एपीआई गेटवे एसिंक्रोनस कनेक्शन "
            "पूलिंग, सामान्यीकृत कुंजियों के साथ रेडिस कैशिंग और प्रत्येक प्रमाणित उपयोगकर्ता के लिए सख्त दर सीमा का उपयोग करता है।"
        ),
    ),
    TranslationBenchmarkCase(
        case_id="tr_en_hi_complex_medium",
        category="complex_sentence",
        length_bucket="medium",
        source_language="English",
        target_language="Hindi",
        input_text=(
            "Although the quarterly revenue exceeded expectations across European markets, the leadership "
            "team postponed expansion until supply-chain bottlenecks and regulatory audits were fully resolved."
        ),
        reference_text=(
            "यद्यपि यूरोपीय बाजारों में तिमाही राजस्व अपेक्षाओं से अधिक रहा, फिर भी नेतृत्व टीम ने "
            "आपूर्ति-श्रृंखला की बाधाओं और नियामक ऑडिट के पूरी तरह हल होने तक विस्तार को स्थगित कर दिया।"
        ),
    ),
    TranslationBenchmarkCase(
        case_id="tr_en_hi_long_paragraph",
        category="long_paragraph",
        length_bucket="long",
        source_language="English",
        target_language="Hindi",
        input_text=_LONG_PARAGRAPH_EN,
        reference_text=_LONG_PARAGRAPH_HI,
    ),
    # --- Hindi -> English ---
    TranslationBenchmarkCase(
        case_id="tr_hi_en_everyday",
        category="everyday",
        length_bucket="short",
        source_language="Hindi",
        target_language="English",
        input_text="कल सुबह दस बजे हमारी मुख्य बैठक शुरू होगी।",
        reference_text="Our main meeting will start tomorrow morning at ten o'clock.",
    ),
    TranslationBenchmarkCase(
        case_id="tr_hi_en_grammar_sov",
        category="grammar_structure",
        length_bucket="short",
        source_language="Hindi",
        target_language="English",
        input_text="यदि आपने समय पर फॉर्म जमा कर दिया होता, तो आपका आवेदन स्वीकृत हो जाता।",
        reference_text="If you had submitted the form on time, your application would have been approved.",
        notes="SOV conditional counterfactual structure.",
    ),
    TranslationBenchmarkCase(
        case_id="tr_hi_en_idiom",
        category="idiom",
        length_bucket="short",
        source_language="Hindi",
        target_language="English",
        input_text="अंत भला तो सब भला।",
        reference_text="All is well that ends well.",
    ),
    # --- English -> Spanish ---
    TranslationBenchmarkCase(
        case_id="tr_en_es_everyday",
        category="everyday",
        length_bucket="short",
        source_language="English",
        target_language="Spanish",
        input_text="Technology brings people closer together, regardless of distance.",
        reference_text="La tecnología acerca a las personas, sin importar la distancia.",
    ),
    TranslationBenchmarkCase(
        case_id="tr_en_es_idiom",
        category="idiom",
        length_bucket="short",
        source_language="English",
        target_language="Spanish",
        input_text="Fixing that legacy bug turned out to be a piece of cake.",
        reference_text="Arreglar ese error antiguo resultó ser pan comido.",
    ),
    TranslationBenchmarkCase(
        case_id="tr_en_es_long_paragraph",
        category="long_paragraph",
        length_bucket="long",
        source_language="English",
        target_language="Spanish",
        input_text=_LONG_PARAGRAPH_EN,
        reference_text=_LONG_PARAGRAPH_ES,
    ),
    # --- English -> French ---
    TranslationBenchmarkCase(
        case_id="tr_en_fr_formal",
        category="formal",
        length_bucket="short",
        source_language="English",
        target_language="French",
        input_text="Please find attached the signed agreement for your review.",
        reference_text="Veuillez trouver ci-joint l'accord signé pour votre examen.",
    ),
    TranslationBenchmarkCase(
        case_id="tr_en_fr_complex_medium",
        category="complex_sentence",
        length_bucket="medium",
        source_language="English",
        target_language="French",
        input_text=(
            "Even though the server experienced heavy traffic overnight, automated failover ensured "
            "that no customer transactions were lost during maintenance."
        ),
        reference_text=(
            "Bien que le serveur ait connu un trafic intense pendant la nuit, le basculement automatique a garanti "
            "qu'aucune transaction client ne soit perdue durant la maintenance."
        ),
    ),
    # --- English -> German ---
    TranslationBenchmarkCase(
        case_id="tr_en_de_technical",
        category="technical",
        length_bucket="short",
        source_language="English",
        target_language="German",
        input_text="All authentication tokens are encrypted using SHA-256 and expire after 24 hours.",
        reference_text="Alle Authentifizierungstoken werden mit SHA-256 verschlüsselt und laufen nach 24 Stunden ab.",
    ),
    # --- English -> Japanese ---
    TranslationBenchmarkCase(
        case_id="tr_en_ja_question",
        category="question",
        length_bucket="short",
        source_language="English",
        target_language="Japanese",
        input_text="Where can I download the monthly financial report?",
        reference_text="月次の財務報告書はどこからダウンロードできますか？",
    ),
    # --- English -> Chinese ---
    TranslationBenchmarkCase(
        case_id="tr_en_zh_technical",
        category="technical",
        length_bucket="short",
        source_language="English",
        target_language="Chinese",
        input_text="The distributed cache refreshes expired records automatically in the background.",
        reference_text="分布式缓存在后台自动刷新过期记录。",
    ),
    # --- English -> Arabic ---
    TranslationBenchmarkCase(
        case_id="tr_en_ar_everyday",
        category="everyday",
        length_bucket="short",
        source_language="English",
        target_language="Arabic",
        input_text="Welcome to the global language intelligence platform.",
        reference_text="مرحبًا بكم في منصة الذكاء اللغوي العالمية.",
    ),
    # --- English -> Portuguese ---
    TranslationBenchmarkCase(
        case_id="tr_en_pt_everyday",
        category="everyday",
        length_bucket="short",
        source_language="English",
        target_language="Portuguese",
        input_text="Our voice assistant supports real-time translation between two speakers.",
        reference_text="Nosso assistente de voz oferece tradução em tempo real entre dois interlocutores.",
    ),
    # --- English -> Korean ---
    TranslationBenchmarkCase(
        case_id="tr_en_ko_everyday",
        category="everyday",
        length_bucket="short",
        source_language="English",
        target_language="Korean",
        input_text="Please speak clearly into the microphone to begin transcription.",
        reference_text="전사를 시작하려면 마이크에 대고 또렷하게 말씀해 주세요.",
    ),
    # --- English -> Italian ---
    TranslationBenchmarkCase(
        case_id="tr_en_it_grammar",
        category="grammar_structure",
        length_bucket="short",
        source_language="English",
        target_language="Italian",
        input_text="The report was reviewed by the committee before publication.",
        reference_text="Il rapporto è stato esaminato dal comitato prima della pubblicazione.",
    ),
    # --- English -> Russian ---
    TranslationBenchmarkCase(
        case_id="tr_en_ru_everyday",
        category="everyday",
        length_bucket="short",
        source_language="English",
        target_language="Russian",
        input_text="Every user session is protected with strict access controls.",
        reference_text="Каждая пользовательская сессия защищена строгим контролем доступа.",
    ),
]


LANGUAGE_DETECTION_BENCHMARK_CASES: list[LanguageDetectionBenchmarkCase] = [
    LanguageDetectionBenchmarkCase(
        case_id="ld_en_1",
        category="monolingual",
        expected_language="English",
        input_text="The API gateway validates user credentials before forwarding requests.",
    ),
    LanguageDetectionBenchmarkCase(
        case_id="ld_hi_1",
        category="monolingual",
        expected_language="Hindi",
        input_text="कृपया अपनी भाषा चुनें और अनुवाद बटन दबाएं।",
    ),
    LanguageDetectionBenchmarkCase(
        case_id="ld_es_1",
        category="latin_script",
        expected_language="Spanish",
        input_text="¿Dónde está la estación de tren más cercana a la plaza?",
        notes="Latin script disambiguation check.",
    ),
    LanguageDetectionBenchmarkCase(
        case_id="ld_fr_1",
        category="latin_script",
        expected_language="French",
        input_text="Bonjour, je voudrais réserver une table pour deux personnes ce soir.",
        notes="Latin script disambiguation check.",
    ),
    LanguageDetectionBenchmarkCase(
        case_id="ld_de_1",
        category="latin_script",
        expected_language="German",
        input_text="Bitte überprüfen Sie die Netzwerkeinstellungen vor dem Neustart.",
        notes="Latin script disambiguation check.",
    ),
    LanguageDetectionBenchmarkCase(
        case_id="ld_it_1",
        category="latin_script",
        expected_language="Italian",
        input_text="Buongiorno, potrebbe indicarmi la strada per il museo nazionale?",
        notes="Latin script disambiguation check.",
    ),
    LanguageDetectionBenchmarkCase(
        case_id="ld_pt_1",
        category="latin_script",
        expected_language="Portuguese",
        input_text="Você poderia enviar o relatório financeiro ainda hoje à tarde?",
        notes="Latin script disambiguation check.",
    ),
    LanguageDetectionBenchmarkCase(
        case_id="ld_ja_1",
        category="cjk_kana",
        expected_language="Japanese",
        input_text="明日の会議は午前十時からオンラインで開催されます。",
    ),
    LanguageDetectionBenchmarkCase(
        case_id="ld_zh_1",
        category="cjk_han",
        expected_language="Chinese",
        input_text="分布式系统需要稳定的缓存和合理的超时设置。",
    ),
    LanguageDetectionBenchmarkCase(
        case_id="ld_ko_1",
        category="hangul",
        expected_language="Korean",
        input_text="오늘 오후에 새로운 번역 모델을 테스트할 예정입니다.",
    ),
    LanguageDetectionBenchmarkCase(
        case_id="ld_ar_1",
        category="arabic_script",
        expected_language="Arabic",
        input_text="نرحب بكم في نظام الترجمة الفورية متعدد اللغات.",
    ),
    LanguageDetectionBenchmarkCase(
        case_id="ld_ru_1",
        category="cyrillic",
        expected_language="Russian",
        input_text="Пожалуйста, проверьте подключение к серверу перед началом теста.",
    ),
    LanguageDetectionBenchmarkCase(
        case_id="ld_hinglish_1",
        category="code_switched",
        expected_language="Hindi",
        input_text="मैं कल office जा रहा हूँ because there is an urgent deployment.",
        is_code_switched=True,
        notes="Devanagari + English code-switched sentence.",
    ),
    LanguageDetectionBenchmarkCase(
        case_id="ld_romanized_hi_1",
        category="code_switched",
        expected_language="Hindi",
        input_text="Aap kal subah meeting mein join karoge kya?",
        is_code_switched=True,
        notes="Romanized Hindi (code-switched/transliterated); tests Latin-script limitations.",
    ),
]


TTS_BENCHMARK_CASES: list[TtsBenchmarkCase] = [
    TtsBenchmarkCase("tts_en", "English", "en-US-AriaNeural", "Welcome to the OMNILANG neural speech benchmark."),
    TtsBenchmarkCase("tts_hi", "Hindi", "hi-IN-SwaraNeural", "ओमनीलैंग वॉयस अनुवाद प्रणाली में आपका स्वागत है।"),
    TtsBenchmarkCase("tts_es", "Spanish", "es-ES-ElviraNeural", "Bienvenidos a la evaluación de síntesis de voz."),
    TtsBenchmarkCase("tts_fr", "French", "fr-FR-DeniseNeural", "Bienvenue dans le test de synthèse vocale neuronale."),
    TtsBenchmarkCase("tts_de", "German", "de-DE-KatjaNeural", "Willkommen zur Sprachausgabe-Bewertung von OMNILANG."),
    TtsBenchmarkCase("tts_ja", "Japanese", "ja-JP-NanamiNeural", "オムニラングの音声合成ベンチマークへようこそ。"),
    TtsBenchmarkCase("tts_zh", "Chinese", "zh-CN-XiaoxiaoNeural", "欢迎使用全语通智能语音合成评测系统。"),
    TtsBenchmarkCase("tts_ar", "Arabic", "ar-SA-ZariyahNeural", "مرحبًا بكم في اختبار جودة النطق الصوتي."),
    TtsBenchmarkCase("tts_pt", "Portuguese", "pt-BR-FranciscaNeural", "Bem-vindo ao teste de síntese de fala em português."),
    TtsBenchmarkCase("tts_ko", "Korean", "ko-KR-SunHiNeural", "옴니랭 음성 합성 품질 평가에 오신 것을 환영합니다."),
    TtsBenchmarkCase("tts_it", "Italian", "it-IT-ElsaNeural", "Benvenuti nella valutazione della sintesi vocale."),
    TtsBenchmarkCase("tts_ru", "Russian", "ru-RU-SvetlanaNeural", "Добро пожаловать в тестирование синтеза речи."),
]


def serialize_benchmarks_catalog() -> dict:
    return {
        "translation_cases": [asdict(c) for c in TRANSLATION_BENCHMARK_CASES],
        "language_detection_cases": [asdict(c) for c in LANGUAGE_DETECTION_BENCHMARK_CASES],
        "tts_cases": [asdict(c) for c in TTS_BENCHMARK_CASES],
        "stt_conditions": STT_BENCHMARK_CONDITIONS,
        "unsupported_language_directions": UNSUPPORTED_LANGUAGE_DIRECTIONS,
    }
