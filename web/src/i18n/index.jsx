/**
 * 轻量 i18n：以中文原文为 key（源码里的中文保持不变），再按语言查表。
 *
 *   import { useT, t } from '../i18n';
 *   const t = useT();            // 组件内（语言切换时会整树重挂载，所以直接用即可）
 *   t('快捷创作')                  // → 'Quick Create' / 'Sáng tạo nhanh' / '快捷创作'
 *   t('已选 {n} 项', { n: 3 })     // 占位符
 *
 * 非组件代码（api.js、常量等）可直接 `import { t }`，读取当前语言。
 * 翻译表放在 ./locales/*.js，每个文件 `export default { en: {...}, vi: {...} }`，自动合并。
 * 查不到时：先按「带 {占位符} 的模板」做正则匹配（用于服务端动态报错），仍没有就回退到中文原文。
 */
import { createContext, useContext, useEffect, useMemo, useState } from 'react';

export const LANGS = [
  { code: 'zh', label: '中文', short: '中' },
  { code: 'en', label: 'English', short: 'EN' },
  { code: 'vi', label: 'Tiếng Việt', short: 'VI' },
];

const STORAGE_KEY = 'museapi.lang';

const modules = import.meta.glob('./locales/*.js', { eager: true });
const dict = { en: {}, vi: {} };
for (const m of Object.values(modules)) {
  const d = m.default || {};
  Object.assign(dict.en, d.en || {});
  Object.assign(dict.vi, d.vi || {});
}

// 带占位符的模板 → 正则（懒编译）
const patternCache = {};
function patternsFor(lang) {
  if (patternCache[lang]) return patternCache[lang];
  const list = [];
  for (const [zh, tr] of Object.entries(dict[lang] || {})) {
    if (!/\{\w+\}/.test(zh)) continue;
    const names = [];
    const src = zh
      .split(/(\{\w+\})/)
      .map((part) => {
        const mm = part.match(/^\{(\w+)\}$/);
        if (mm) {
          names.push(mm[1]);
          return '([\\s\\S]*?)';
        }
        return part.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      })
      .join('');
    list.push({ re: new RegExp(`^${src}$`), names, tr });
  }
  patternCache[lang] = list;
  return list;
}

function detect() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved && LANGS.some((l) => l.code === saved)) return saved;
  } catch { /* ignore */ }
  const nav = (typeof navigator !== 'undefined' && navigator.language) || 'en';
  if (/^vi/i.test(nav)) return 'vi';
  if (/^zh/i.test(nav)) return 'zh';
  return 'en';
}

let current = detect();

function fill(str, vars) {
  if (!vars) return str;
  return str.replace(/\{(\w+)\}/g, (m, k) => (vars[k] === undefined || vars[k] === null ? m : String(vars[k])));
}

/** 翻译：key 是中文原文 */
export function t(zh, vars) {
  if (typeof zh !== 'string' || !zh) return zh;
  if (current === 'zh') return fill(zh, vars);
  const table = dict[current] || {};
  const hit = table[zh];
  if (hit !== undefined) return fill(hit, vars);
  // 服务端/动态文案：按模板匹配
  for (const p of patternsFor(current)) {
    const mm = zh.match(p.re);
    if (mm) {
      const v = {};
      p.names.forEach((n, i) => { v[n] = mm[i + 1]; });
      return fill(p.tr, v);
    }
  }
  return fill(zh, vars);
}

export const getLang = () => current;

/** 给 toLocaleString / Intl 用 */
export const dateLocale = () => ({ zh: 'zh-CN', en: 'en-US', vi: 'vi-VN' }[current] || 'en-US');

const Ctx = createContext({ lang: current, setLang: () => {} });

export function I18nProvider({ children }) {
  const [lang, setLangState] = useState(current);

  const setLang = (code) => {
    if (!LANGS.some((l) => l.code === code)) return;
    current = code;
    try { localStorage.setItem(STORAGE_KEY, code); } catch { /* ignore */ }
    setLangState(code);
  };

  useEffect(() => {
    document.documentElement.lang = { zh: 'zh-CN', en: 'en', vi: 'vi' }[lang];
    document.title = t('MuseAPI-Video · AI 视频创作平台');
  }, [lang]);

  const value = useMemo(() => ({ lang, setLang }), [lang]);
  // key={lang}：切换语言时整树重挂载，保证模块级常量/缓存里的文案也刷新
  return (
    <Ctx.Provider value={value}>
      <div key={lang} className="h-full">{children}</div>
    </Ctx.Provider>
  );
}

export const useLang = () => useContext(Ctx);
/** 组件内取 t（与模块级 t 相同，但会订阅语言变化） */
export function useT() {
  useContext(Ctx);
  return t;
}

/** 语言切换下拉。compact=true 时只显示缩写（侧栏用） */
export function LangSwitcher({ compact = false, className = '' }) {
  const { lang, setLang } = useLang();
  return (
    <select
      value={lang}
      onChange={(e) => setLang(e.target.value)}
      title="Language"
      aria-label="Language"
      className={
        'cursor-pointer rounded-lg border border-white/10 bg-[#161c2c] text-mist-100 outline-none transition hover:border-brand-400/50 ' +
        (compact ? 'h-8 w-[52px] px-1 text-center text-[11px] font-semibold ' : 'h-8 px-2 text-[12px] ') +
        className
      }
    >
      {LANGS.map((l) => (
        <option key={l.code} value={l.code}>
          {compact ? l.short : l.label}
        </option>
      ))}
    </select>
  );
}
