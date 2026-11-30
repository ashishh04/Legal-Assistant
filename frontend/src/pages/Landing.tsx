import { Link } from "react-router-dom";
import { ArrowRight, ArrowUpRight, Check, History, Languages, Moon, Quote, ShieldCheck, Sun } from "lucide-react";
import justiceScales from "../assets/photos/justice-scales.jpg";
import ladyJustice from "../assets/photos/lady-justice.jpg";
import stepAssign from "../assets/photos/step-assign.jpg";
import stepClose from "../assets/photos/step-close.jpg";
import stepFollowUp from "../assets/photos/step-follow-up.jpg";
import stepRegister from "../assets/photos/step-register.jpg";
import { BrandBadge, BrandWordmark, Monogram } from "../components/Brand";
import { buttonCls } from "../components/ui";
import { useSession } from "../session";

const STEPS = [
  { title: "Register", text: "Record the infringement and its evidence.", image: stepRegister },
  { title: "Assign", text: "Give every case an owner.", image: stepAssign },
  { title: "Follow up", text: "Deadlines with automatic alerts.", image: stepFollowUp },
  { title: "Close", text: "Record the outcome and close.", image: stepClose },
];

const ASSURANCES = [
  { icon: ShieldCheck, text: "Access by role" },
  { icon: Languages, text: "English and Arabic" },
  { icon: History, text: "Every change on record" },
];

const WORKSPACE_POINTS = [
  "Answers from the case files, with sources",
  "Deadlines that remind their owners",
  "Evidence fingerprinted on arrival",
];

const FOOTER_LINKS: { title: string; links: { label: string; to: string; external?: boolean }[] }[] = [
  { title: "Workspace", links: [
    { label: "Overview", to: "/login?next=%2F" },
    { label: "Cases", to: "/login?next=%2Fcases" },
    { label: "Follow-ups", to: "/login?next=%2Ffollow-ups" },
    { label: "Documents", to: "/login?next=%2Fdocuments" },
  ] },
  { title: "Have a question?", links: [
    { label: "Sign in", to: "/login" },
    { label: "Forgotten your password?", to: "/login" },
  ] },
  { title: "Ferrero", links: [
    { label: "Ferrero Rocher", to: "https://www.ferrerorocher.com/", external: true },
    { label: "The Ferrero Group", to: "https://www.ferrero.com/", external: true },
  ] },
];

/** The public front page, in the language of the brand's own site: the badge in a white header, an ivory quilted panel
 *  in a hairline gold frame beside a photograph lit in gold, a strip of foil under each picture, editorial photo cards,
 *  and a chocolate footer under a gold diamond. Photographs: src/assets/CREDITS.md. */
export default function Landing() {
  const { publicInfo, theme, toggleTheme } = useSession();
  const org = publicInfo?.org_name;
  const discover = () => document.getElementById("how-it-works")?.scrollIntoView({ behavior: "smooth", block: "start" });
  return (
    <div className="flex h-full flex-col overflow-y-auto bg-surface">
      <header className="relative z-20 shrink-0 bg-surface">
        <div className="mx-auto grid h-[80px] w-full max-w-[1240px] grid-cols-[auto_1fr] items-center gap-4 px-4 sm:px-10 md:h-[112px] md:grid-cols-[1fr_auto_1fr]">
          <span className="hidden text-[12.5px] font-semibold uppercase tracking-[0.2em] text-heading md:block">Legal &amp; Brand Protection</span>
          <Link to="/" aria-label="Ferrero Case Intelligence" className="flex items-center gap-3 justify-self-start md:col-start-2 md:justify-self-center">
            <BrandBadge height={56} className="md:hidden" />
            <BrandBadge height={88} className="hidden md:block" />
            <span className="text-[8.5px] font-semibold uppercase leading-[1.5] tracking-[0.3em] text-accent-ink md:hidden">Case<br />Intelligence</span>
          </Link>
          <nav className="flex items-center justify-end gap-1 sm:gap-3 md:col-start-3" aria-label="Page">
            <button type="button" onClick={toggleTheme} aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              className="grid size-9 place-items-center rounded-sm text-ink-2 transition-colors hover:bg-surface-3 hover:text-ink">
              {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
            </button>
            <Link to="/login"
              className="inline-flex h-9 items-center whitespace-nowrap px-2 text-[12.5px] font-semibold uppercase tracking-[0.16em] text-heading underline-offset-[6px] transition-colors hover:text-accent-ink hover:underline">
              Sign in
            </Link>
          </nav>
        </div>
      </header>

      {/* the opening: a framed message beside the brand's gold */}
      <section className="relative shrink-0">
        <div aria-hidden className="quilted absolute inset-x-0 bottom-20 top-0 lg:bottom-28" />
        <div className="relative mx-auto grid w-full max-w-[1240px] grid-cols-1 items-center gap-y-10 px-6 pb-8 pt-10 sm:px-10 lg:grid-cols-[minmax(0,0.94fr)_minmax(0,1.06fr)] lg:pb-12 lg:pt-14">
          <div className="gold-frame min-w-0 px-7 py-10 animate-fade-up sm:px-12 sm:py-14 lg:-me-24 lg:pe-36">
            <p className="eyebrow">Ferrero Case Intelligence</p>
            <h1 className="font-display mt-6 text-balance text-[42px] font-semibold uppercase leading-[0.98] text-heading sm:text-[56px] xl:text-[62px]">
              Every case, from report to <span className="gold-text-deep">closure</span>
            </h1>
            <p className="mt-6 max-w-[27rem] text-[16.5px] font-light leading-relaxed text-ink-2">
              Register, assign, follow up and close infringement cases, with every step on record.
            </p>
            <div className="mt-9 flex flex-wrap items-center gap-x-6 gap-y-4">
              <Link to="/login" className={buttonCls("primary", "lg", "h-[52px] gap-3 px-9 text-[13px] tracking-[0.28em]")}>
                Sign in <ArrowRight size={16} />
              </Link>
              {org && <span className="text-[13px] text-muted">For the legal team of {org}</span>}
            </div>
          </div>
          <figure className="relative z-10 min-w-0 animate-fade-in">
            <div className="relative h-[340px] overflow-hidden bg-brand shadow-overlay sm:h-[440px] lg:h-[560px]">
              <img src={ladyJustice} alt="Lady Justice holding her golden scales beneath a gilded ceiling" fetchPriority="high"
                className="size-full object-cover" style={{ objectPosition: "90% 50%" }} />
            </div>
            <div aria-hidden className="foil-strip h-[5px]" />
          </figure>
        </div>
      </section>

      <section className="mx-auto w-full max-w-[1240px] shrink-0 px-6 sm:px-10" aria-label="Assurances">
        <ul className="flex flex-wrap items-center justify-center gap-x-6 gap-y-3 py-5 text-[13.5px] text-ink-2">
          {ASSURANCES.map(({ icon: Icon, text }, i) => (
            <li key={text} className="flex items-center gap-6">
              {i > 0 && <span aria-hidden className="diamond size-[5px] text-accent max-sm:hidden" />}
              <span className="flex items-center gap-2"><Icon size={16} className="text-accent-ink" strokeWidth={1.6} />{text}</span>
            </li>
          ))}
        </ul>
      </section>

      {/* what the team protects: the photograph reaches out of the quilted panel, the words sit in a gold frame */}
      <section className="mx-auto w-full max-w-[1240px] shrink-0 px-6 pt-8 sm:px-10 lg:pt-14" aria-labelledby="brand-protection">
        <div className="quilted grid grid-cols-1 items-center gap-y-10 px-5 py-10 sm:px-10 lg:ms-[7%] lg:grid-cols-[minmax(0,0.82fr)_minmax(0,1.18fr)] lg:gap-x-14 lg:px-0 lg:py-16">
          <figure className="relative mx-auto w-full max-w-[400px] lg:-ms-[16%] lg:max-w-none">
            <img src={justiceScales} alt="The golden scales of justice" loading="lazy"
              className="aspect-[4/5] w-full object-cover shadow-overlay" style={{ objectPosition: "50% 50%" }} />
            <div aria-hidden className="foil-strip h-[5px]" />
          </figure>
          <div className="gold-frame min-w-0 px-7 py-10 sm:px-12 sm:py-12 lg:me-12">
            <p className="eyebrow">Brand protection</p>
            <h2 id="brand-protection" className="font-display mt-5 text-balance text-[34px] font-semibold uppercase leading-[1] text-heading sm:text-[46px]">
              Every golden detail, protected
            </h2>
            <p className="mt-5 max-w-[31rem] text-[15.5px] font-light leading-relaxed text-ink-2">
              Counterfeit pralines, lookalike packaging, unauthorised online sellers: every report becomes a case with an
              owner, a deadline and a complete record, from the first test purchase to the final judgment.
            </p>
            <button type="button" onClick={discover} className={buttonCls("primary", "lg", "mt-8 h-[52px] px-10 text-[13px] tracking-[0.3em]")}>
              Discover
            </button>
          </div>
        </div>
      </section>

      {/* how it works: editorial photo cards */}
      <section id="how-it-works" className="mx-auto w-full max-w-[1240px] shrink-0 scroll-mt-6 px-6 pb-20 pt-20 sm:px-10" aria-labelledby="how-it-works-title">
        <div className="flex flex-col items-center text-center">
          <p className="eyebrow">How it works</p>
          <h2 id="how-it-works-title" className="font-display mt-4 text-[34px] font-semibold uppercase leading-none text-heading sm:text-[42px]">
            Four steps, one record
          </h2>
          <span aria-hidden className="mt-5 block h-px w-10 bg-accent" />
        </div>
        <ol className="mt-14 grid gap-x-7 gap-y-12 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map(({ title, text, image }, i) => (
            <li key={title} className="group min-w-0">
              <div className="relative">
                <div className="overflow-hidden bg-surface-3">
                  <img src={image} alt="" aria-hidden loading="lazy" className="photo-zoom aspect-[4/3] w-full object-cover" />
                </div>
                <div aria-hidden className="foil-strip h-[3px]" />
                <span aria-hidden className="absolute -bottom-6 start-5 grid size-[52px] place-items-center bg-surface shadow-pop">
                  <span className="font-display gold-text-deep text-[28px] font-semibold leading-none">0{i + 1}</span>
                </span>
              </div>
              <h3 className="font-display mt-10 text-[25px] font-semibold leading-tight text-heading"><span className="sr-only">Step {i + 1}: </span>{title}</h3>
              <p className="mt-1.5 max-w-[16rem] text-[14px] leading-relaxed text-ink-2">{text}</p>
            </li>
          ))}
        </ol>
      </section>

      {/* the workspace itself, on a chocolate band */}
      <section className="brand-surface relative shrink-0 overflow-hidden text-on-brand" aria-labelledby="workspace">
        <div className="mx-auto grid w-full max-w-[1240px] grid-cols-1 items-center gap-x-16 gap-y-14 px-6 py-20 sm:px-10 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)] lg:py-24">
          <div className="min-w-0">
            <p className="eyebrow text-brand-accent">Inside the workspace</p>
            <h2 id="workspace" className="font-display mt-5 text-balance text-[34px] font-semibold uppercase leading-[1] text-on-brand sm:text-[44px]">
              Cases, deadlines and documents, in <span className="gold-text">one place</span>
            </h2>
            <ul className="mt-9 grid gap-4 text-[15px] text-on-brand/85">
              {WORKSPACE_POINTS.map((p) => (
                <li key={p} className="flex items-center gap-4"><span aria-hidden className="diamond size-[7px] text-brand-accent" />{p}</li>
              ))}
            </ul>
            <Link to="/login" className={buttonCls("primary", "lg", "mt-10 h-[52px] gap-3 px-9 text-[13px] tracking-[0.28em]")}>
              Sign in <ArrowRight size={16} />
            </Link>
          </div>
          <div className="relative min-w-0 pt-6 lg:pt-0"><ProductSketch /></div>
        </div>
      </section>

      <Footer org={org} />
    </div>
  );
}

/** Ends a sentence with one full stop, also after a name that already ends with one ("… S.A."). */
function sentence(text: string) {
  return text.endsWith(".") ? text : `${text}.`;
}

/** The chocolate footer of the brand's site: the gold wordmark, columns of links under gold serif headings. */
function Footer({ org }: { org?: string }) {
  const year = new Date().getFullYear();
  return (
    <footer className="relative mt-auto shrink-0 border-t border-brand-accent/25 bg-brand text-on-brand">
      <span aria-hidden className="absolute left-1/2 top-0 size-3 -translate-x-1/2 -translate-y-1/2 rotate-45 bg-brand-accent" />
      <div className="mx-auto max-w-[1240px] px-6 pb-8 pt-16 sm:px-10">
        <div className="grid gap-x-10 gap-y-12 sm:grid-cols-2 lg:grid-cols-[1.3fr_1fr_1fr_1fr]">
          <div>
            <Link to="/" aria-label="Ferrero Case Intelligence" className="inline-block"><BrandWordmark height={52} /></Link>
            <p className="mt-3 text-[9px] font-semibold uppercase tracking-[0.3em] text-brand-accent">Case Intelligence</p>
            <p className="mt-5 max-w-[17rem] text-[13.5px] leading-relaxed text-on-brand-muted">
              {sentence(`The case workspace of the Legal & Brand Protection team${org ? ` of ${org}` : ""}`)}
            </p>
          </div>
          {FOOTER_LINKS.map((col) => (
            <nav key={col.title} aria-label={col.title}>
              <h2 className="font-display text-[26px] font-semibold leading-tight text-brand-accent">{col.title}</h2>
              <span aria-hidden className="mt-3 block h-px w-full max-w-[12rem] bg-gradient-to-r from-brand-accent/45 to-transparent" />
              <ul className="mt-5 grid gap-2.5 text-[14px] text-on-brand/85">
                {col.links.map((l) => (
                  <li key={l.label}>
                    {l.external ? (
                      <a href={l.to} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 transition-colors hover:text-brand-accent">
                        {l.label}<ArrowUpRight size={13} className="opacity-60" />
                      </a>
                    ) : <Link to={l.to} className="transition-colors hover:text-brand-accent">{l.label}</Link>}
                  </li>
                ))}
              </ul>
            </nav>
          ))}
        </div>
        <div className="mt-14 flex flex-wrap items-center justify-between gap-x-8 gap-y-2 border-t border-white/10 pt-6 text-[12.5px] text-on-brand-muted">
          <span>{sentence(`© ${year}${org ? ` ${org}` : ""}`)} All rights reserved.</span>
          <span>Ferrero Rocher and its logo are trademarks of the Ferrero Group.</span>
        </div>
      </div>
    </footer>
  );
}

/** An illustration of the product, made from the app's own pieces (no real case data: this page is public). It is
 *  always drawn in the light theme, as a picture on the chocolate band. */
function ProductSketch() {
  const rows = [
    { day: "5", title: "Store to remove infringing products", meta: "Compliance deadline · decision due", due: "Due today", leaf: "border-warning-line", band: "bg-warning-soft text-warning-ink", pill: "bg-warning-soft text-warning-ink" },
    { day: "11", title: "Hearing, Commercial Court", meta: "Hearing bundle prepared", due: "In 6 days", leaf: "border-accent-line", band: "bg-accent-soft text-accent-ink", pill: "bg-accent-soft text-accent-ink" },
    { day: "19", title: "Follow-up test purchase", meta: "Next action · assigned to counsel", due: "In 14 days", leaf: "border-line", band: "bg-surface-3 text-muted", pill: "bg-surface-3 text-ink-2" },
  ];
  return (
    <div data-theme="light" className="relative mx-auto w-full min-w-0 max-w-[540px]" aria-hidden>
      <div className="rounded-xl border border-white/10 bg-surface p-5 shadow-overlay">
        <div className="mb-4 flex items-center justify-between">
          <div className="font-display text-[20px] font-semibold leading-none text-heading">Needs attention</div>
          <span className="text-[12.5px] text-muted">This week</span>
        </div>
        <ul className="divide-y divide-line">
          {rows.map((r) => (
            <li key={r.title} className="flex items-center gap-3.5 py-3 first:pt-1 last:pb-1">
              <span className={`w-11 shrink-0 overflow-hidden rounded-md border bg-surface text-center ${r.leaf}`}>
                <span className={`block py-[2px] text-[9.5px] font-semibold uppercase tracking-[0.1em] ${r.band}`}>Nov</span>
                <span className="block py-1 text-[15px] font-semibold leading-none text-ink">{r.day}</span>
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[13.5px] font-medium text-ink">{r.title}</span>
                <span className="block truncate text-[12.5px] text-muted">{r.meta}</span>
              </span>
              <span className={`shrink-0 rounded-full px-2.5 py-[3px] text-[11.5px] font-medium ${r.pill}`}>{r.due}</span>
            </li>
          ))}
        </ul>
      </div>

      <div className="relative -mt-5 ms-auto w-[90%] rounded-xl border border-line bg-surface p-4 shadow-overlay sm:-mt-6 sm:w-[86%] lg:-me-4">
        <div className="flex items-center gap-2.5">
          <Monogram size={28} />
          <span className="font-display text-[17px] font-semibold leading-none text-heading">Ferrero Assistant</span>
          <span className="ms-auto rounded-sm bg-surface-3 px-2 py-0.5 text-[11.5px] font-medium text-ink-2">EN · AR</span>
        </div>
        <p className="ms-auto mt-3.5 w-fit rounded-2xl rounded-ee-sm bg-brand-2 px-3.5 py-2 text-[13px] text-on-brand">What did the court award?</p>
        <p className="mt-3 text-[13.5px] leading-relaxed text-ink">
          The court awarded compensation and ordered the infringing goods destroyed
          <span className="ms-1 inline-grid size-[18px] place-items-center rounded-sm bg-accent-soft align-[1px] text-[10.5px] font-semibold text-accent-ink ring-1 ring-accent-line">1</span>
        </p>
        <span className="mt-3 inline-flex items-center gap-1.5 rounded-sm border border-line bg-surface-2 px-2 py-1 text-[12px] text-ink-2">
          <Quote size={12} className="text-accent-ink" /> Judgment · Operative part
        </span>
      </div>

      <div className="absolute -top-5 end-6 hidden items-center gap-2 rounded-full border border-good-line bg-good-soft py-1.5 pe-3.5 ps-2.5 shadow-pop sm:flex lg:-end-3">
        <span className="grid size-5 place-items-center rounded-full bg-good text-white"><Check size={12} strokeWidth={3} /></span>
        <span className="text-[12.5px] font-medium text-good-ink">Tamper check passed</span>
      </div>
    </div>
  );
}
