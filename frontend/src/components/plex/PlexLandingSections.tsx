import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useTheme } from '../../state/theme';
import { CATEGORIES, SAMPLE_SUBJECTS } from '../../data/plexSampleData';
import '../../styles/plex-landing.css';

export function PlexLandingSections() {
  const { effective: theme } = useTheme();
  const [heroPaused, setHeroPaused] = useState(false);
  const [lightPlaying, setLightPlaying] = useState(false);
  const [darkPlaying, setDarkPlaying] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [activeSubjectIndex, setActiveSubjectIndex] = useState(0);
  const [boardPaused, setBoardPaused] = useState(false);
  const [selectedCategoryId, setSelectedCategoryId] = useState<string | null>(null);

  const lightVideoRef = useRef<HTMLVideoElement | null>(null);
  const darkVideoRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    const mq = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    if (!mq) return;
    const sync = () => setReducedMotion(mq.matches);
    sync();
    mq.addEventListener?.('change', sync);
    return () => mq.removeEventListener?.('change', sync);
  }, []);

  useEffect(() => {
    const activeVideo = theme === 'dark' ? darkVideoRef.current : lightVideoRef.current;
    const inactiveVideo = theme === 'dark' ? lightVideoRef.current : darkVideoRef.current;

    if (inactiveVideo && !inactiveVideo.paused) {
      inactiveVideo.pause();
    }

    if (!activeVideo) return;
    if (heroPaused || reducedMotion) {
      activeVideo.pause();
    } else {
      activeVideo.play().catch(() => {
        // Fallback to still poster image if autoplay is blocked
      });
    }
  }, [theme, heroPaused, reducedMotion]);

  useEffect(() => {
    if (boardPaused || reducedMotion) return;
    const id = window.setInterval(() => {
      setActiveSubjectIndex((prev) => (prev + 1) % SAMPLE_SUBJECTS.length);
    }, 5500);
    return () => window.clearInterval(id);
  }, [boardPaused, reducedMotion]);

  const activeSubject = SAMPLE_SUBJECTS[activeSubjectIndex] ?? SAMPLE_SUBJECTS[0];
  const selectedCategory = CATEGORIES.find((c) => c.id === selectedCategoryId) ?? null;

  return (
    <div className="plex-landing">
      {/* Hero Section */}
      <section className="hero" id="hero-section" aria-labelledby="plex-hero-heading">
        <div className="hero-stage">
          <div className="hero-media-frame" id="hero-media-frame">
            {/* Daylight poster + video */}
            <div className={`hero-scene hero-scene--light ${theme === 'light' ? 'is-active' : ''}`} id="hero-scene-light">
              <img
                className="hero-layer hero-poster"
                src="/images/review-master-hero-light.webp"
                alt="Daylight limestone plinth with camera, smartphone, and boxed ceramic lamp in front of a café table and museum walkway"
                decoding="async"
              />
              {!reducedMotion && (
                <video
                  ref={lightVideoRef}
                  className={`hero-layer hero-video ${lightPlaying ? 'is-playing' : ''}`}
                  src="/videos/review-master-hero-light-clean.mp4"
                  poster="/images/review-master-hero-light.webp"
                  autoPlay={theme === 'light' && !heroPaused}
                  muted
                  loop
                  playsInline
                  preload="auto"
                  aria-hidden="true"
                  onPlaying={() => setLightPlaying(true)}
                  onPause={() => setLightPlaying(false)}
                  onError={() => setLightPlaying(false)}
                />
              )}
            </div>

            {/* Blue-hour poster + video */}
            <div className={`hero-scene hero-scene--dark ${theme === 'dark' ? 'is-active' : ''}`} id="hero-scene-dark">
              <img
                className="hero-layer hero-poster"
                src="/images/review-master-hero-dark.webp"
                alt="Blue-hour museum café and slate plinth with camera, smartphone, and boxed ceramic lamp"
                decoding="async"
              />
              {!reducedMotion && (
                <video
                  ref={darkVideoRef}
                  className={`hero-layer hero-video ${darkPlaying ? 'is-playing' : ''}`}
                  src="/videos/review-master-hero-dark-clean.mp4"
                  poster="/images/review-master-hero-dark.webp"
                  autoPlay={theme === 'dark' && !heroPaused}
                  muted
                  loop
                  playsInline
                  preload="auto"
                  aria-hidden="true"
                  onPlaying={() => setDarkPlaying(true)}
                  onPause={() => setDarkPlaying(false)}
                  onError={() => setDarkPlaying(false)}
                />
              )}
            </div>
          </div>
          <div className="hero-scrim" aria-hidden="true" />

          {!reducedMotion && (
            <button
              type="button"
              className="hero-media-toggle"
              id="hero-media-toggle"
              aria-pressed={heroPaused}
              aria-label={heroPaused ? 'Play background video' : 'Pause background video'}
              onClick={() => setHeroPaused((p) => !p)}
            >
              <span>{heroPaused ? 'Play' : 'Pause'}</span>
            </button>
          )}

          <div className="container hero-inner">
            <div className="hero-copy">
              <p className="eyebrow hero-eyebrow">One product across many stores</p>
              <h1 id="plex-hero-heading" className="hero-title">
                One item. Many opinions. A&nbsp;clearer choice.
              </h1>
              <p className="hero-subtitle">
                Compare reviews of the exact same product across e-commerce marketplaces, buyer forums, and lab tests—alongside dining and public places.
              </p>
              <div className="hero-cta-row">
                <Link to="/app/compare" className="btn btn-hero-primary btn-lg">
                  Compare products
                </Link>
                <a href="#categories" className="btn btn-hero-link">
                  Explore reviews
                </a>
                <a href="#how-it-works" className="btn btn-hero-link">
                  How it works
                </a>
              </div>
              <p className="hero-footnote">
                Inspecting one product across stores is distinct from comparing two competing products. Illustrative data shown; external ratings, community notes, and Review Master takeaways remain separate.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Signature Animation: The Review Board */}
      <section className="review-board-band" aria-label="Sample Review Board">
        <div className="container">
          <div className="review-board-wrap">
            <div className="review-board" id="review-board" aria-label="Sample Review Board">
              <div className="board-toolbar">
                <div className="board-toolbar-left">
                  <span className="sample-pill">Review Board</span>
                  <span className="board-category-label">{activeSubject.categoryLabel}</span>
                </div>
                <div className="board-controls">
                  <div className="board-tabs" role="tablist" aria-label="Sample subjects">
                    {SAMPLE_SUBJECTS.map((subj, idx) => (
                      <button
                        key={subj.id}
                        type="button"
                        role="tab"
                        aria-selected={idx === activeSubjectIndex}
                        className={`board-tab ${idx === activeSubjectIndex ? 'is-active' : ''}`}
                        onClick={() => {
                          setActiveSubjectIndex(idx);
                          setBoardPaused(true);
                        }}
                      >
                        {subj.tabLabel}
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    className="board-pause-btn"
                    aria-pressed={boardPaused}
                    aria-label={boardPaused ? 'Resume Review Board rotation' : 'Pause Review Board rotation'}
                    onClick={() => setBoardPaused((p) => !p)}
                  >
                    <span>{boardPaused ? 'Play' : 'Pause'}</span>
                  </button>
                </div>
              </div>

              <div className="board-stage" aria-live="polite">
                <div className="board-subject-row">
                  <div className="board-thumb-frame">
                    <img src={activeSubject.image} alt={activeSubject.imageAlt || activeSubject.title} />
                  </div>
                  <div>
                    <h2 className="board-subject-title">{activeSubject.title}</h2>
                    <p className="board-subject-meta">{activeSubject.meta}</p>
                  </div>
                </div>

                <div className="board-excerpts">
                  {activeSubject.excerpts.map((ex, i) => (
                    <article key={`${activeSubject.id}-ex-${i}`} className={`excerpt-card excerpt-card--${ex.type}`}>
                      <div className="excerpt-header">
                        <span className={`source-badge source-badge--${ex.type}`}>{ex.typeLabel}</span>
                        <span className="excerpt-metric">{ex.metric}</span>
                      </div>
                      <p className="excerpt-quote">{ex.quote}</p>
                      <p className="excerpt-source">{ex.source}</p>
                    </article>
                  ))}
                </div>

                <div className="board-takeaway">
                  <div className="takeaway-header">
                    <span className="takeaway-label">Review Master Takeaway</span>
                    <span className="confidence-pill">{activeSubject.confidence}</span>
                  </div>
                  <p className="takeaway-copy">{activeSubject.takeaway}</p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Category Section */}
      <section className="section categories-section" id="categories" aria-labelledby="categories-heading">
        <div className="container">
          <div className="section-header">
            <div>
              <p className="eyebrow">Product-first scope &amp; expansion</p>
              <h2 id="categories-heading" className="section-title">Start with products. Expand everywhere you decide.</h2>
            </div>
            <p className="section-desc">
              Review Master leads with e-commerce products compared across stores, and expands into apps, dining, stays, and public places.
            </p>
          </div>

          <div className="category-grid">
            {CATEGORIES.map((cat) => (
              <button
                key={cat.id}
                type="button"
                className={`category-card card-3d ${cat.featured ? 'category-card--featured' : ''}`}
                aria-expanded={selectedCategoryId === cat.id}
                onClick={() => setSelectedCategoryId((prev) => (prev === cat.id ? null : cat.id))}
              >
                <div className="category-surface card-3d-surface">
                  <div className="category-media">
                    <img src={cat.image} alt={cat.imageAlt || cat.name} />
                  </div>
                  <div className="category-body">
                    <span className="category-status">{cat.status}</span>
                    <h3 className="category-name">{cat.name}</h3>
                    <p className="category-caption">{cat.caption}</p>
                  </div>
                </div>
              </button>
            ))}
          </div>

          {selectedCategory && (
            <div className="category-preview-panel" aria-live="polite">
              <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center', gap: '12px' }}>
                <div>
                  <strong>{selectedCategory.name}</strong>
                  <p className="small muted" style={{ margin: '4px 0 0' }}>{selectedCategory.previewSummary}</p>
                </div>
                <Link to="/app/compare" className="btn btn-primary btn-sm">
                  Open Compare
                </Link>
              </div>
            </div>
          )}
        </div>
      </section>

      {/* How It Works Section */}
      <section className="section how-section" id="how-it-works" aria-labelledby="how-heading">
        <div className="container">
          <div className="section-header">
            <div>
              <p className="eyebrow">Methodology</p>
              <h2 id="how-heading" className="section-title">How Review Master works</h2>
            </div>
            <p className="section-desc">
              A structured look at the same item without collapsing distinct voices into one opaque score.
            </p>
          </div>

          <div className="how-grid">
            <ol className="steps-list">
              <li className="step-card card-3d">
                <span className="step-num" aria-hidden="true">01</span>
                <div>
                  <h3 className="step-title">Find an item</h3>
                  <p className="step-copy">
                    Look up one exact product SKU (such as WH-400 headphones) before you compare it against a rival model—or inspect an app, restaurant, hotel, or place.
                  </p>
                </div>
              </li>
              <li className="step-card card-3d">
                <span className="step-num" aria-hidden="true">02</span>
                <div>
                  <h3 className="step-title">Inspect the sources</h3>
                  <p className="step-copy">
                    Read external store ratings, community threads, and independent lab tests side by side for that exact item.
                  </p>
                </div>
              </li>
              <li className="step-card card-3d">
                <span className="step-num" aria-hidden="true">03</span>
                <div>
                  <h3 className="step-title">Decide with context</h3>
                  <p className="step-copy">
                    Know whether a single item is reliable across stores before deciding if you want to compare two different products head-to-head.
                  </p>
                </div>
              </li>
            </ol>

            <aside className="comparison-card card-3d" aria-label="Sample comparison: single rating versus cross-source takeaway">
              <div className="comparison-header">
                <span className="sample-pill">Comparison Example</span>
                <span className="comparison-item">One Product Across Stores · WH-400</span>
              </div>

              <div className="comparison-mode-note">
                <strong>One product across stores</strong> (WH-400 on Store A vs. Store B) reveals rating gaps on the same item—unlike <strong>comparing two products</strong> (WH-400 vs. Model B).
              </div>

              <div className="comparison-block comparison-single">
                <div className="comparison-label">Single Marketplace Rating</div>
                <div className="comparison-metric">
                  <span className="metric-score">4.7 ★</span>
                  <span className="metric-meta">Marketplace A · 2,140 ratings</span>
                </div>
                <p className="comparison-note">
                  Hides that Marketplace B averages 4.2 ★ and 40% of audio threads flag hinge creak and wind-noise on calls.
                </p>
              </div>

              <div className="comparison-divider" aria-hidden="true">vs.</div>

              <div className="comparison-block comparison-synthesis">
                <div className="comparison-label-row">
                  <span className="comparison-label">Review Master Takeaway</span>
                  <span className="confidence-badge">Evidence confidence: High</span>
                </div>
                <p className="comparison-takeaway">
                  “Comfort and cabin noise cancellation are verified across both marketplaces and lab tests. Outdoor call clarity drops sharply in wind—flagged in Marketplace B reviews and confirmed by lab voice tests.”
                </p>
                <div className="source-attribution-strip">
                  <span>Store A: 4.7/5</span>
                  <span>Store B: 4.2/5</span>
                  <span>Lab: 8.4/10</span>
                </div>
              </div>
            </aside>
          </div>
        </div>
      </section>
    </div>
  );
}
