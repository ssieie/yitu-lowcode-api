#!/usr/bin/env node
/**
 * 从 Yitu 低代码平台的组件静态脚本 ({key}@{version}.js) 中精确提取默认配置。
 *
 * 原理：组件脚本是 AMD define(name, deps, factory) 模块，导出 { component, config, configVue }。
 * 本脚本在隔离的 Node vm 沙箱中以轻量 Proxy 模拟 vue/naiveUi/pinia/DOM，实例化 config.default，
 * 输出浏览器拖入画布时生成的真实默认 attr / chartConfig / option / styles / newAttr / seriesItem。
 *
 * 用法：
 *   node extract_schema.js <component_bundle.js>
 */
'use strict';

const fs = require('fs');
const vm = require('vm');

function makeProxy(name = 'mock') {
  const fn = function (...args) {
    if (args.length === 1 && typeof args[0] === 'object' && args[0] !== null) {
      return args[0];
    }
    return makeProxy(name + '()');
  };
  return new Proxy(fn, {
    get(target, prop) {
      if (prop === Symbol.toPrimitive) return () => '';
      if (prop === 'then') return undefined;
      if (prop === '__esModule') return true;
      if (prop === 'default') return makeProxy(name + '.default');
      if (prop === 'pushScopeId' || prop === 'popScopeId') return () => {};
      if (prop === 'defineComponent') return (x) => x;
      if (
        prop === 'createElementVNode' ||
        prop === 'createVNode' ||
        prop === 'createTextVNode' ||
        prop === 'createStaticVNode' ||
        prop === 'createCommentVNode'
      ) {
        return () => ({});
      }
      if (prop === 'computed' || prop === 'ref' || prop === 'reactive' || prop === 'shallowRef') {
        return (x) => ({ value: typeof x === 'function' ? undefined : x });
      }
      if (prop in target) return target[prop];
      return makeProxy(name + '.' + String(prop));
    },
    construct() {
      return makeProxy('new ' + name);
    },
  });
}

function extractFromCode(code) {
  let exported = null;
  const mockWin = makeProxy('window');
  const sandbox = {
    console: { log() {}, warn() {}, error() {}, info() {}, debug() {} },
    setTimeout: () => 0,
    clearTimeout: () => {},
    setInterval: () => 0,
    clearInterval: () => {},
    queueMicrotask: () => {},
    URL,
    URLSearchParams,
    TextEncoder,
    TextDecoder,
    atob,
    btoa,
    Intl,
    performance: { now: () => 0 },
    Object,
    Array,
    String,
    Number,
    Boolean,
    Date,
    Math,
    JSON,
    RegExp,
    Error,
    TypeError,
    RangeError,
    Symbol,
    Map,
    Set,
    WeakMap,
    WeakSet,
    Promise,
    Proxy,
    Reflect,
    Uint8Array,
    Int8Array,
    Uint16Array,
    Int16Array,
    Int32Array,
    Uint32Array,
    Float32Array,
    Float64Array,
    ArrayBuffer,
    DataView,
    window: mockWin,
    self: mockWin,
    globalThis: undefined,
    document: makeProxy('document'),
    navigator: { userAgent: 'Mozilla/5.0', platform: 'Win32', language: 'zh-CN' },
    location: { href: 'http://localhost/', protocol: 'http:', host: 'localhost', pathname: '/' },
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    sessionStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    CSS: { supports: () => false },
    matchMedia: () => ({ matches: false, addListener: () => {}, addEventListener: () => {} }),
    MutationObserver: class {
      observe() {}
      disconnect() {}
    },
    ResizeObserver: class {
      observe() {}
      disconnect() {}
    },
    IntersectionObserver: class {
      observe() {}
      disconnect() {}
    },
    requestAnimationFrame: () => 0,
    cancelAnimationFrame: () => {},
    define(name, deps, factory) {
      if (typeof deps === 'function') {
        factory = deps;
        deps = [];
      }
      const resolved = (deps || []).map((d) => makeProxy(d));
      exported = factory(...resolved);
    },
  };
  sandbox.globalThis = sandbox;

  vm.runInNewContext(code, sandbox, { timeout: 8000 });

  let mod = exported && (exported.default || exported);
  if (mod && !mod.config) {
    const firstKey = Object.keys(mod).find((k) => mod[k] && mod[k].config);
    if (firstKey) mod = mod[firstKey];
  }
  const cfgMod = mod && mod.config;
  const CfgClass = typeof cfgMod === 'function' ? cfgMod : cfgMod && cfgMod.default;
  if (!CfgClass) {
    throw new Error('未在组件脚本中找到 config 导出，顶层键: ' + Object.keys(mod || {}).join(','));
  }
  const inst = typeof CfgClass === 'function' ? new CfgClass() : CfgClass;

  // JSON 往返会剥离不可序列化的函数/Proxy，与浏览器提交给 /tComponentIns 的结果保持一致
  const clean = (val) => (val === undefined ? null : JSON.parse(JSON.stringify(val)));

  return {
    key: inst.key || (inst.chartConfig && inst.chartConfig.key) || null,
    attr: clean(inst.attr),
    chartConfig: clean(inst.chartConfig),
    option: clean(inst.option),
    styles: clean(inst.styles),
    newAttr: clean(inst.newAttr),
    seriesItem: cfgMod && cfgMod.seriesItem ? clean(cfgMod.seriesItem) : null,
  };
}

function main() {
  const filePath = process.argv[2];
  if (!filePath) {
    process.stderr.write('用法: node extract_schema.js <component_bundle.js>\n');
    process.exit(2);
  }
  const code = fs.readFileSync(filePath, 'utf8');
  const result = extractFromCode(code);
  process.stdout.write(JSON.stringify(result, null, 2) + '\n');
}

main();
