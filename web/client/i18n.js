// Русский и кыргызский язык формы. Русские тексты статичной разметки берутся из самой страницы,
// здесь только перевод на кыргызский и строки, которые подставляет form.js.

const LANG_KEY = 'karavan_lang';

const KY = {
  title: 'Coca‑Cola караваны: чекти каттоо',
  demo: 'Сыноо версиясы',
  h1: 'Coca‑Cola караваны менен Жаңы жылдык керемет',
  capToy: 'Оюнчук караван',
  capTrip: 'Саякат мүмкүнчүлүгү',
  lead: '2 френч-дог + 2 бөтөлкө Coca‑Cola 0,5 л = оюнчук караван жана саякатка чыгуу мүмкүнчүлүгү!',
  cta: 'Чекти каттоо',
  equation: '2 френч-дог плюс 2 бөтөлкө Coca‑Cola 0,5 литр барабар оюнчук караван жана саякатка чыгуу мүмкүнчүлүгү',
  regTitle: 'Чекти каттоо',
  regSub: 'Кассада толтуруп, экранды кассирге көрсөтүңүз.',
  soldOut: 'Сувенирлер түгөндү, бирок утуш оюну уланууда: катталган ар бир чек — саякатка купон.',
  msPhone: 'Аты жана телефон',
  msReceipt: 'Чек',
  msConsent: 'Макулдук',
  msKassa: 'Касса',
  phoneTitle: 'Аты жана телефон',
  namePh: 'Атыңыз',
  phoneHint: 'Эгер утуп алсаңыз, ушул номер аркылуу сиз менен байланышабыз. Бир номерден бир нече чек каттоого болот.',
  photoTitle: 'Чектин сүрөтү',
  photoAlt: 'Чектин сүрөтү',
  photoHint: 'Толугу менен, чек жакшы окулгандай',
  consentTitle: 'Макулдук',
  consent: '<a href="rules.html" target="_blank">Акциянын эрежелерин</a> кабыл алам жана <a href="privacy.html" target="_blank">жеке маалыматтарды иштетүү саясатына</a> ылайык жеке маалыматтарымды иштетүүгө макулдук берем.',
  entryLabel: 'Купондун номери',
  iTitleReg: 'Чек катталды!',
  toyDueTitle: 'Сизге оюнчук тиешелүү — Coca‑Cola караваны',
  swipeLabel: 'Кассада сүрүңүз →',
  swipeAria: 'Оюнчукту алуу',
  toyDueHint: 'Кассирдин көзүнчө манжаңыз менен сүрүңүз — ал оюнчукту берет. Оюнчук бир номерге бир гана жолу берилет.',
  toyGivenTitle: 'Оюнчук берилди',
  toyOther: 'Бул номер боюнча оюнчук мурда алынган. Чек утуш оюнуна катышат.',
  toySoldOut: 'Сувенирлер түгөндү, бирок чек утуш оюнуна катышат.',
  iText: 'Купон жаңы жылдык караван менен <span class="prizes">8</span> саякаттын утуш оюнуна катышат. Купондун номери ушул бетте калат.',
  moreText: 'Комбо менен ар бир жаңы чек — дагы бир купон жана көбүрөөк мүмкүнчүлүк. Бир гана сыйлык утуп алууга болот.',
  another: 'Дагы бир чек каттоо',
  cTitle: 'Өтүнмө утуш оюнунан алынды',
  again: 'Чекти кайра каттоо',
  howTitle: '«Coca‑Cola караваны» акциясына кантип катышуу керек',
  how1b: 'Комбо сатып алыңыз',
  how1: '«Coca‑Cola караваны» комбосу: 2 френч-дог жана 2 бөтөлкө Coca‑Cola 0,5 л.',
  how2b: 'Чекти каттаңыз',
  how2: 'Кассадагы QR-кодду сканерлеп, чекти телефон номериңиз менен каттаңыз. Бир чекти бир гана жолу каттоого болот.',
  how3b: 'Coca‑Cola оюнчук караванын алыңыз',
  how3: 'Оюнчук караван бир телефон номерине бир гана жолу, запаста болгонго чейин берилет: бардыгы 1 500 даана.',
  how4b: 'Утуш оюнуна катышыңыз',
  how4: 'Катталган ар бир чек — жаңы жылдык караван менен саякаттардын утуш оюнуна купон: чек канча көп болсо, мүмкүнчүлүк ошончо көп. Бардыгы болуп <span class="prizes">8</span> саякат ойнотулат, бир катышуучу бирөөнү гана утуп ала алат. Утуш оюну 21-декабрда саат 15:00дө Instagram @partnerneft барагында түз эфирде өтөт.',
  footRules: 'Акциянын эрежелери',
  footPrivacy: 'Жеке маалыматтарды иштетүү саясаты',
};

// Строки, которые подставляет form.js.
const STRINGS = {
  ru: {
    station: 'АЗС №{n}',
    processing: 'Обрабатываем фото…',
    replacePhoto: 'Заменить фото',
    takePhoto: 'Сфотографировать чек',
    nameErr: 'Введите имя',
    givenAt: 'АЗС №{n} · {time}',
    fileBad: 'Не удалось открыть файл. Попробуйте другое фото.',
    phoneErr: 'Введите номер в формате +996 XXX XXX XXX',
    photoErr: 'Загрузите фото чека',
    consentErr: 'Нужно принять правила акции и согласие на обработку данных',
    checking: 'Отправляем заявку…',
    submit: 'Зарегистрировать чек',
  },
  ky: {
    station: 'АЗС №{n}',
    processing: 'Сүрөт иштетилүүдө…',
    replacePhoto: 'Сүрөттү алмаштыруу',
    takePhoto: 'Чекти сүрөткө тартуу',
    nameErr: 'Атыңызды жазыңыз',
    givenAt: 'АЗС №{n} · {time}',
    fileBad: 'Файлды ачуу мүмкүн болгон жок. Башка сүрөттү колдонуп көрүңүз.',
    phoneErr: 'Номерди +996 XXX XXX XXX форматында киргизиңиз',
    photoErr: 'Чектин сүрөтүн жүктөңүз',
    consentErr: 'Акциянын эрежелерин жана маалыматтарды иштетүүгө макулдукту кабыл алуу керек',
    checking: 'Өтүнмө жөнөтүлүүдө…',
    submit: 'Чекти каттоо',
  },
};

// Ответы сервера приходят на русском: переводим известные сообщения.
const SERVER_KY = [
  [/^Этот чек уже зарегистрирован\. Один чек/, () => 'Бул чек мурда катталган. Бир чекти бир гана жолу каттоого болот.'],
  [/^Не удалось зарегистрировать чек/, () => 'Чекти каттоо мүмкүн болгон жок. Кайра аракет кылыңыз.'],
  [/^Введите номер в формате/, () => STRINGS.ky.phoneErr],
  [/^Введите имя/, () => STRINGS.ky.nameErr],
  [/^Игрушка по этому номеру уже получена/, () => KY.toyOther],
  [/^Игрушка по этой заявке уже выдана/, () => 'Бул өтүнмө боюнча оюнчук мурда берилген.'],
  [/^Сувениры закончились/, () => KY.toySoldOut],
  [/^Заявка не участвует/, () => 'Өтүнмө акцияга катышпайт.'],
  [/^Нужно согласие/, () => STRINGS.ky.consentErr],
  [/^Фото слишком большое/, () => 'Сүрөт өтө чоң (10 МБдан ашык).'],
  [/^Файл не похож на фото/, () => 'Файл сүрөткө окшобойт. Чектин сүрөтүн жүктөңүз.'],
  [/^Слишком большое изображение/, () => 'Сүрөт өтө чоң. Чекти кайра сүрөткө тартыңыз.'],
  [/^Нет связи с сервером/, () => 'Сервер менен байланыш жок. Интернетти текшерип, кайра аракет кылыңыз.'],
  [/^Слишком много попыток/, () => 'Аракет өтө көп. Бир нече мүнөттөн кийин кайталаңыз.'],
  [/^Сервер перегружен/, () => 'Сервер ашыкча жүктөлгөн. Бир мүнөттөн кийин кайра аракет кылыңыз.'],
  [/^Ошибка сервера \((\d+)\)/, m => `Сервер катасы (${m[1]})`],
  [/^(Машинку|Игрушку) не забрали вовремя/, () => 'Оюнчук өз убагында алынган жок.'],
  [/^Чек не подтвердили на кассе вовремя/, () => 'Чек кассада өз убагында ырасталган жок. Аны кайра каттасаңыз болот.'],
  [/^Отменена на кассе/, () => 'Кассада жокко чыгарылды.'],
];

const I18n = {
  lang: 'ru',
  ru: {},

  t(key, vars = {}) {
    const s = STRINGS[this.lang][key] ?? STRINGS.ru[key] ?? key;
    return s.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? '');
  },

  // Перевод ответа сервера; незнакомое сообщение (например, причина отмены от кассира) оставляем как есть.
  server(msg) {
    if (this.lang !== 'ky' || !msg) return msg;
    for (const [re, fn] of SERVER_KY) {
      const m = msg.match(re);
      if (m) return fn(m);
    }
    return msg;
  },

  apply(lang) {
    this.lang = lang === 'ky' ? 'ky' : 'ru';
    document.documentElement.lang = this.lang;
    const dict = this.lang === 'ky' ? KY : this.ru;
    document.title = dict.title;
    document.querySelectorAll('[data-i18n]').forEach(el => { el.textContent = dict[el.dataset.i18n]; });
    document.querySelectorAll('[data-i18n-html]').forEach(el => { el.innerHTML = dict[el.dataset.i18nHtml]; });
    document.querySelectorAll('[data-i18n-aria]').forEach(el => { el.setAttribute('aria-label', dict[el.dataset.i18nAria]); });
    document.querySelectorAll('[data-i18n-alt]').forEach(el => { el.alt = dict[el.dataset.i18nAlt]; });
    document.querySelectorAll('[data-i18n-ph]').forEach(el => { el.placeholder = dict[el.dataset.i18nPh]; });
    document.querySelectorAll('.lang-switch button').forEach(b => b.setAttribute('aria-pressed', b.dataset.lang === this.lang));
    try { localStorage.setItem(LANG_KEY, this.lang); } catch {}
    document.dispatchEvent(new CustomEvent('langchange'));
  },

  init() {
    // Русский оригинал запоминаем до первого переключения.
    this.ru.title = document.title;
    document.querySelectorAll('[data-i18n]').forEach(el => { this.ru[el.dataset.i18n] = el.textContent; });
    document.querySelectorAll('[data-i18n-html]').forEach(el => { this.ru[el.dataset.i18nHtml] = el.innerHTML; });
    document.querySelectorAll('[data-i18n-aria]').forEach(el => { this.ru[el.dataset.i18nAria] = el.getAttribute('aria-label'); });
    document.querySelectorAll('[data-i18n-alt]').forEach(el => { this.ru[el.dataset.i18nAlt] = el.alt; });
    document.querySelectorAll('[data-i18n-ph]').forEach(el => { this.ru[el.dataset.i18nPh] = el.placeholder; });

    document.querySelectorAll('.lang-switch button').forEach(b =>
      b.addEventListener('click', () => this.apply(b.dataset.lang)));

    let saved = new URLSearchParams(location.search).get('lang');
    if (!saved) try { saved = localStorage.getItem(LANG_KEY); } catch {}
    if (saved === 'ky') this.apply('ky');
  },
};

I18n.init();
