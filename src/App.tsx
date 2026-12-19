import {
  ArrowDownRight,
  ArrowUpRight,
  Bot,
  Check,
  CircleDollarSign,
  Dices,
  MessageCircle,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';

type Feature = {
  index: string;
  icon: typeof Dices;
  title: string;
  text: string;
};

type Step = {
  index: string;
  title: string;
  text: string;
};

const features: Feature[] = [
  {
    index: '01',
    icon: Dices,
    title: 'Европейская рулетка',
    text: 'Классические ставки от красного и чёрного до конкретного числа от 0 до 36.',
  },
  {
    index: '02',
    icon: CircleDollarSign,
    title: 'Демо-баланс',
    text: 'Можно спокойно разобраться в механике бота без реальных денег и лишнего риска.',
  },
  {
    index: '03',
    icon: ShieldCheck,
    title: 'Всё в Telegram',
    text: 'История, статистика, промокоды и быстрые раунды находятся внутри привычного мессенджера.',
  },
];

const steps: Step[] = [
  { index: '01', title: 'Открой бота', text: 'Перейди в Telegram по кнопке на странице и нажми Start.' },
  { index: '02', title: 'Выбери ставку', text: 'Бот покажет доступные исходы и понятные коэффициенты.' },
  { index: '03', title: 'Сделай ход', text: 'Запусти раунд и следи за результатом в одном диалоге.' },
];

function App() {
  return (
    <div className="site-shell">
      <div className="grain" />
      <header className="site-header">
        <a className="brand" href="#about" aria-label="Roulette — начало страницы">
          <span className="brand-mark"><Bot size={19} /></span>
          <span className="brand-copy"><strong>Roulette</strong><small>telegram bot</small></span>
        </a>

        <nav className="nav-island glass-panel" aria-label="Навигация по странице">
          <a className="nav-link active" href="#about">О боте</a>
          <a className="nav-link" href="#features">Возможности</a>
          <a className="nav-link" href="#start">Как начать</a>
          <a className="nav-link" href="#faq">FAQ</a>
        </nav>

        <a className="header-cta" href="https://t.me/roulettegame111_bot" target="_blank" rel="noreferrer">
          Открыть бота <ArrowUpRight size={15} />
        </a>
      </header>

      <main>
        <section className="hero-section section-shell" id="about">
          <div className="hero-copy">
            <div className="eyebrow"><span className="eyebrow-line" /> TELEGRAM BOT / 01</div>
            <h1>Рулетка в Telegram.<br /><span>Только главное.</span></h1>
            <p className="hero-description">@roulettegame111_bot — это быстрые раунды, понятные ставки и лёгкий способ провести время прямо в Telegram.</p>
            <div className="hero-actions">
              <a className="primary-button" href="https://t.me/roulettegame111_bot" target="_blank" rel="noreferrer">Перейти в Telegram <ArrowUpRight size={16} /></a>
              <a className="secondary-button" href="#features">Узнать больше <ArrowDownRight size={15} /></a>
            </div>
            <div className="hero-meta">
              <div><strong>0—36</strong><span>европейская рулетка</span></div>
              <div><strong>24/7</strong><span>доступен в Telegram</span></div>
              <div><strong>FREE</strong><span>демо-формат</span></div>
            </div>
          </div>

          <div className="bot-preview glass-panel">
            <div className="preview-orbit orbit-one" />
            <div className="preview-orbit orbit-two" />
            <div className="preview-grid" />
            <div className="preview-topline"><span>BOT PROFILE</span><span>NO. 111</span></div>
            <div className="preview-content">
              <div className="bot-avatar"><Dices size={28} /></div>
              <div className="preview-label">Рулетка в Telegram</div>
              <h2>@roulettegame111_bot</h2>
              <p>Классическая игра.<br />Минималистичный формат.</p>
              <div className="preview-tags"><span>RUS</span><span>0—36</span><span>DEMO</span></div>
            </div>
            <div className="preview-footer"><span><span className="mini-dot" /> Бот готов к запуску</span><ArrowUpRight size={15} /></div>
          </div>
        </section>

        <section className="intro-section section-shell" id="features">
          <div className="section-heading">
            <div className="eyebrow"><span className="eyebrow-line" /> ВНУТРИ БОТА / 02</div>
            <h2>Простой вход.<br /><span>Чистый опыт.</span></h2>
          </div>
          <p className="section-lead">Без перегруженных экранов и сложных правил. Бот ведёт по шагам, чтобы можно было сразу начать и не отвлекаться от главного.</p>
        </section>

        <section className="feature-grid section-shell">
          {features.map(({ index, icon: Icon, title, text }) => (
            <article className="feature-card glass-panel" key={index}>
              <div className="card-topline"><span>{index} / 03</span><Icon size={18} /></div>
              <div className="feature-icon"><Icon size={20} /></div>
              <h3>{title}</h3>
              <p>{text}</p>
              <span className="card-arrow"><ArrowUpRight size={15} /></span>
            </article>
          ))}
        </section>

        <section className="start-section section-shell" id="start">
          <div className="start-heading">
            <div className="eyebrow"><span className="eyebrow-line" /> ТРИ ШАГА / 03</div>
            <h2>Начать можно<br /><span>за минуту.</span></h2>
          </div>
          <div className="steps-list">
            {steps.map(({ index, title, text }) => (
              <div className="step-row" key={index}>
                <span className="step-index">{index}</span>
                <div><h3>{title}</h3><p>{text}</p></div>
                <Check size={16} />
              </div>
            ))}
          </div>
        </section>

        <section className="faq-section section-shell" id="faq">
          <div className="faq-heading">
            <div className="eyebrow"><span className="eyebrow-line" /> FAQ / 04</div>
            <h2>Коротко<br /><span>о важном.</span></h2>
          </div>
          <div className="faq-list">
            <details open><summary>Это сайт с игрой?</summary><p>Нет. Здесь только презентация бота. Все игровые действия происходят внутри Telegram.</p></details>
            <details><summary>Используются реальные деньги?</summary><p>Нет. Бот создан для демо-формата и знакомства с механикой рулетки.</p></details>
            <details><summary>Где открыть бота?</summary><p>Нажми любую кнопку «Открыть бота» на странице — она ведёт прямо в Telegram.</p></details>
          </div>
        </section>
      </main>

      <footer className="site-footer section-shell">
        <div className="footer-brand"><span className="brand-mark"><Bot size={17} /></span><span><strong>Roulette</strong><small>telegram edition</small></span></div>
        <div className="footer-note"><Sparkles size={14} /> Минималистичный вход в игру</div>
        <a className="footer-link" href="https://t.me/roulettegame111_bot" target="_blank" rel="noreferrer"><MessageCircle size={15} /> @roulettegame111_bot <ArrowUpRight size={14} /></a>
      </footer>
    </div>
  );
}

export default App;
