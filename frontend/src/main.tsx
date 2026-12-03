import React, { useEffect, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { App as AntApp, ConfigProvider, theme } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { App } from './app/App';
import { useUI } from './shared/state';
import './styles/index.css';
const client = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, staleTime: 10000, refetchOnWindowFocus: true, gcTime: 300000 },
    mutations: { retry: 0 },
  },
});
const fontFamily =
  '"Inter Variable", "Inter", "SF Pro Text", "Segoe UI Variable", -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei UI", sans-serif';
function Root() {
  const mode = useUI((s) => s.theme);
  const [reducedMotion, setReducedMotion] = useState(
    () => window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  );
  useEffect(() => {
    const media = window.matchMedia('(prefers-reduced-motion: reduce)');
    const update = () => setReducedMotion(media.matches);
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);
  useEffect(() => {
    document.documentElement.dataset.theme = mode;
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute('content', mode === 'dark' ? '#0A0C18' : '#EEF1F9');
  }, [mode]);
  const dark = mode === 'dark';
  return (
    <ConfigProvider
      locale={zhCN}
      theme={{
        algorithm: dark ? theme.darkAlgorithm : theme.defaultAlgorithm,
        token: {
          motion: !reducedMotion,
          colorPrimary: dark ? '#818CF8' : '#4F46E5',
          colorInfo: dark ? '#818CF8' : '#4F46E5',
          colorLink: dark ? '#A5B4FC' : '#4338CA',
          colorText: dark ? '#E7E9F4' : '#171B2E',
          colorTextHeading: dark ? '#F6F7FC' : '#0D1020',
          colorTextSecondary: dark ? '#9AA1BA' : '#5D6478',
          colorTextTertiary: dark ? '#7F869F' : '#7C8299',
          colorTextPlaceholder: dark ? '#727994' : '#9298AC',
          colorBgBase: dark ? '#0A0C18' : '#EEF1F9',
          colorBgContainer: dark ? '#141827' : '#FFFFFF',
          colorBgElevated: dark ? '#1B2033' : '#FFFFFF',
          colorBgLayout: dark ? '#0A0C18' : '#EEF1F9',
          colorBorder: dark ? '#2A3048' : '#DDE2EF',
          colorBorderSecondary: dark ? '#222840' : '#E8ECF6',
          colorTextDisabled: dark ? '#5F6783' : '#A2A8BA',
          colorBgContainerDisabled: dark ? '#1C2236' : '#F1F3FA',
          colorFillQuaternary: dark ? '#1A2034' : '#F5F7FC',
          colorFillSecondary: dark ? '#20263C' : '#F0F3FA',
          colorSuccess: dark ? '#34D399' : '#0F9D6E',
          colorWarning: dark ? '#FBBF24' : '#B45309',
          colorError: dark ? '#FB7185' : '#D92D4B',
          borderRadius: 10,
          borderRadiusLG: 14,
          borderRadiusSM: 7,
          fontSize: 14,
          controlHeight: 38,
          controlHeightLG: 44,
          fontFamily,
          colorBgSpotlight: dark ? '#232941' : '#1B2033',
          boxShadowSecondary: dark
            ? '0 2px 8px rgba(0,0,0,.5), 0 24px 56px -28px rgba(0,0,0,.8)'
            : '0 1px 2px rgba(22,29,58,.05), 0 20px 44px -24px rgba(22,29,58,.28)',
          wireframe: false,
        },
        components: {
          Button: {
            primaryColor: '#FFFFFF',
            primaryShadow: dark
              ? '0 10px 26px -12px rgba(99,102,241,.7)'
              : '0 10px 24px -12px rgba(79,70,229,.55)',
            defaultShadow: 'none',
            dangerShadow: 'none',
            fontWeight: 580,
            borderRadius: 9,
            borderRadiusSM: 8,
            borderRadiusLG: 11,
          },
          Select: {
            optionSelectedBg: dark ? 'rgba(99,102,241,.18)' : '#EEF0FF',
            optionSelectedColor: dark ? '#C7D2FE' : '#312E81',
            optionSelectedFontWeight: 600,
            optionActiveBg: dark ? '#1F2539' : '#F4F6FC',
            borderRadius: 9,
          },
          Table: {
            headerBg: dark ? '#181D30' : '#F7F8FD',
            headerSplitColor: 'transparent',
            rowHoverBg: dark ? '#191F33' : '#F7F9FE',
            borderColor: dark ? '#232941' : '#E8ECF6',
            cellPaddingBlock: 12,
          },
          Input: {
            activeShadow: dark
              ? '0 0 0 3px rgba(129,140,248,.24)'
              : '0 0 0 3px rgba(79,70,229,.13)',
            hoverBorderColor: dark ? '#4C5578' : '#C3C9DC',
            activeBorderColor: dark ? '#818CF8' : '#4F46E5',
            borderRadius: 9,
            paddingBlock: 7,
          },
          InputNumber: { borderRadius: 9, activeShadow: '0 0 0 3px rgba(79,70,229,.13)' },
          Tabs: {
            inkBarColor: dark ? '#818CF8' : '#4F46E5',
            itemSelectedColor: dark ? '#E2E5F5' : '#171B2E',
            itemHoverColor: dark ? '#F6F7FC' : '#0D1020',
            titleFontSize: 13,
            horizontalItemGutter: 26,
            horizontalItemPadding: '12px 0',
          },
          Tag: { defaultBg: dark ? '#1E2438' : '#F3F5FB', defaultColor: dark ? '#B9BFD4' : '#5D6478' },
          Card: { borderRadiusLG: 16, boxShadowTertiary: 'none' },
          Modal: { contentBg: dark ? '#161B2B' : '#FFFFFF', headerBg: 'transparent' },
          Drawer: { colorBgElevated: dark ? '#141827' : '#FCFCFF' },
          Dropdown: { borderRadiusLG: 12, paddingBlock: 6 },
          Tree: { nodeSelectedBg: dark ? 'rgba(99,102,241,.2)' : '#EEF0FF', borderRadius: 7 },
          Collapse: { headerBg: 'transparent', contentBg: 'transparent', headerPadding: '10px 0' },
          Segmented: { itemSelectedBg: dark ? '#232941' : '#FFFFFF', borderRadius: 9 },
          Descriptions: { labelBg: dark ? '#181D30' : '#F7F8FD' },
          Tooltip: { borderRadius: 8, colorBgSpotlight: dark ? '#232941' : '#1B2033' },
          Alert: { borderRadiusLG: 12 },
          Progress: { defaultColor: dark ? '#818CF8' : '#4F46E5' },
          Switch: { handleSize: 18 },
          List: { itemPadding: '14px 0' },
        },
      }}
    >
      <AntApp>
        <QueryClientProvider client={client}>
          <App />
        </QueryClientProvider>
      </AntApp>
    </ConfigProvider>
  );
}
createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <Root />
  </React.StrictMode>,
);
