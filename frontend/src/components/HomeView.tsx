'use client';

import React, { useState, useEffect, useId, useRef } from 'react';
import {
  Bell,
  Crown,
  Download,
  Gift,
  History,
  User,
  ChevronDown,
  LayoutGrid,
  AlertTriangle,
  Menu,
  X,
  MessageCircle,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { getProcessingMethodInfo, type ProcessingMethod } from '../lib/processing';
import HistoryList from './HistoryList';
import ImagePreview from './ImagePreview';
import { HistoryTask, type CreditBalanceResponse, getNotifications, markAllNotificationsRead } from '../lib/api';

type MembershipTag = 'free' | 'basic' | 'premium' | 'enterprise' | string | undefined;

type AccountSummary = {
  credits?: number;
  monthlyProcessed?: number;
  totalProcessed?: number;
  nickname?: string;
  membershipType?: MembershipTag;
  isTestUser?: boolean;
};

interface HomeViewProps {
  onSelectMethod: (method: ProcessingMethod) => void;
  onGoHome: () => void;
  activeMethod: ProcessingMethod | null;
  processingMethods?: ReadonlyArray<ProcessingMethod>;
  navigationLocked?: boolean;
  children?: React.ReactNode;
  onOpenPricingModal: () => void;
  onOpenCreditHistory: () => void;
  onOpenReferralModal?: () => void;
  onLogout?: () => void;
  onRegister?: () => void;
  onOpenAgentManager?: () => void;
  isLoggedIn: boolean;
  isAuthenticating: boolean;
  authError?: string;
  accountSummary?: AccountSummary;
  creditBalance?: CreditBalanceResponse;
  onOpenLoginModal: () => void;
  accessToken?: string;
  historyRefreshToken?: number;
  hasAgentManagement?: boolean;
}

export const WORKSPACE_TOOLS = [
  'extract_pattern', 'prompt_edit', 'style', 'similar_image',
  'watermark_removal', 'noise_removal', 'embroidery', 'flat_to_3d',
  'upscale', 'expand_image', 'seamless_loop',
] as const satisfies ReadonlyArray<ProcessingMethod>;

const formatNumber = (value: number | undefined, fallback: string, fractionDigits = 0) =>
  typeof value === 'number'
    ? value.toLocaleString(undefined, {
      minimumFractionDigits: fractionDigits,
      maximumFractionDigits: fractionDigits,
    })
    : fallback;

const membershipLabel = (membershipType: MembershipTag) => {
  switch (membershipType) {
    case 'premium':
      return '高级会员';
    case 'enterprise':
      return '企业会员';
    case 'basic':
      return '基础会员';
    case 'free':
      return '普通用户';
    default:
      return membershipType;
  }
};

const HomeView: React.FC<HomeViewProps> = ({
  onSelectMethod,
  onGoHome,
  activeMethod,
  processingMethods = [],
  navigationLocked = false,
  children,
  onOpenPricingModal,
  onOpenCreditHistory,
  onOpenReferralModal,
  onLogout,
  onRegister,
  onOpenAgentManager,
  isLoggedIn,
  isAuthenticating,
  authError,
  accountSummary,
  creditBalance,
  onOpenLoginModal,
  accessToken,
  historyRefreshToken = 0,
  hasAgentManagement = false,
}) => {
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const sidebarId = useId();
  const accountId = useId();
  const sidebarToggleRef = useRef<HTMLButtonElement>(null);
  const sidebarCloseRef = useRef<HTMLButtonElement>(null);
  const accountToggleRef = useRef<HTMLButtonElement>(null);
  const workspaceRef = useRef<HTMLElement>(null);
  const previousMethod = useRef(activeMethod);
  const [showHistory, setShowHistory] = useState(false);
  const [selectedTask, setSelectedTask] = useState<HistoryTask | null>(null);
  const [showBatchDownload, setShowBatchDownload] = useState(false);
  const [showNotifications, setShowNotifications] = useState(false);
  const [showUserMenu, setShowUserMenu] = useState(false);
  const [showWechatModal, setShowWechatModal] = useState(false);
  const [notifications, setNotifications] = useState<any[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const creditsLabel = formatNumber(
    creditBalance?.credits ?? accountSummary?.credits,
    isLoggedIn ? '0.00' : '--',
    2,
  );
  const monthlyLabel = formatNumber(accountSummary?.monthlyProcessed, isLoggedIn ? '0' : '--');
  const totalLabel = formatNumber(accountSummary?.totalProcessed, isLoggedIn ? '0' : '--');
  const monthlySpentLabel = formatNumber(creditBalance?.monthlySpent, isLoggedIn ? '0.00' : '--', 2);
  const monthlyUsageText = isLoggedIn
    ? `本月已使用 ${monthlySpentLabel} 积分`
    : '登录后可查看本月积分使用情况';
  const openAccountAction = (action: () => void) => {
    setShowUserMenu(false);
    action();
  };

  const closeSidebar = () => {
    setSidebarOpen(false);
    sidebarToggleRef.current?.focus();
  };

  useEffect(() => {
    if (sidebarOpen) sidebarCloseRef.current?.focus();
    const handleEscape = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      if (sidebarOpen) {
        setSidebarOpen(false);
        sidebarToggleRef.current?.focus();
      } else if (showUserMenu) {
        setShowUserMenu(false);
        accountToggleRef.current?.focus();
      } else if (showNotifications) {
        setShowNotifications(false);
      }
    };
    document.addEventListener('keydown', handleEscape);
    return () => document.removeEventListener('keydown', handleEscape);
  }, [sidebarOpen, showUserMenu, showNotifications]);

  useEffect(() => {
    if (previousMethod.current === activeMethod) return;
    previousMethod.current = activeMethod;
    if (workspaceRef.current) workspaceRef.current.scrollTop = 0;
    if (document.scrollingElement) document.scrollingElement.scrollTop = 0;
  }, [activeMethod]);

  useEffect(() => {
    if (!sidebarOpen) return;
    const desktop = window.matchMedia('(min-width: 1024px)');
    const closeOnDesktop = (event: MediaQueryListEvent) => {
      if (event.matches) setSidebarOpen(false);
    };
    desktop.addEventListener('change', closeOnDesktop);
    return () => desktop.removeEventListener('change', closeOnDesktop);
  }, [sidebarOpen]);

  // 打开全屏层时锁定页面滚动。
  useEffect(() => {
    if (!showBatchDownload && !showHistory && !showWechatModal && !sidebarOpen) return;
    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = originalOverflow;
    };
  }, [showBatchDownload, showHistory, showWechatModal, sidebarOpen]);

  // 获取通知
  useEffect(() => {
    if (isLoggedIn && accessToken) {
      getNotifications(accessToken, { page: 1, page_size: 10 })
        .then((response) => {
          setNotifications(response.data.notifications);
          setUnreadCount(response.data.unreadCount);
        })
        .catch((error) => {
          console.error('Failed to fetch notifications:', error);
        });
    } else {
      setNotifications([]);
      setUnreadCount(0);
    }
  }, [isLoggedIn, accessToken]);

  const handleNotificationClick = async () => {
    if (!showNotifications && unreadCount > 0 && accessToken) {
      try {
        await markAllNotificationsRead(accessToken);
        setUnreadCount(0);
        setNotifications((prev) =>
          prev.map((n) => ({ ...n, isRead: true }))
        );
      } catch (error) {
        console.error('Failed to mark notifications as read:', error);
      }
    }
    setShowNotifications(!showNotifications);
    setShowUserMenu(false);
  };

  const handleUserClick = () => {
    setShowUserMenu(!showUserMenu);
    setShowNotifications(false);
  };

  // 点击外部关闭下拉菜单
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      const target = event.target as Element;
      if (!target.closest('.notification-menu, .notification-menu-panel')) {
        setShowNotifications(false);
      }
      if (!target.closest('.user-menu')) {
        setShowUserMenu(false);
      }
    };

    document.addEventListener('mousedown', handleClickOutside);
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, []);

  const accountActions = [
    { label: '充值积分', icon: Crown, action: onOpenPricingModal },
    { label: '积分明细', icon: User, action: onOpenCreditHistory },
    { label: '查看历史', icon: History, action: () => setShowHistory(true) },
    { label: '批量下载', icon: Download, action: () => setShowBatchDownload(true) },
    ...(hasAgentManagement && onOpenAgentManager
      ? [{ label: '代理管理', icon: ShieldCheck, action: onOpenAgentManager }]
      : []),
    ...(onOpenReferralModal ? [{ label: '我的邀请', icon: Gift, action: onOpenReferralModal }] : []),
  ];

  return (
    <div className="min-h-dvh bg-gray-50 lg:flex lg:h-dvh lg:flex-col">
      <header className="sticky top-0 z-30 shrink-0 border-b border-gray-200 bg-white shadow-sm">
        <div className="flex items-center justify-between gap-2 px-2 py-3 sm:px-4 lg:px-6">
          <div className="flex min-w-0 items-center gap-2 sm:gap-3">
            <button
              type="button"
              ref={sidebarToggleRef}
              onClick={() => {
                setSidebarOpen(true);
                setShowUserMenu(false);
                setShowNotifications(false);
              }}
              aria-label="打开工具菜单"
              aria-expanded={sidebarOpen}
              aria-controls={sidebarId}
              className="inline-flex shrink-0 items-center rounded-lg p-2 text-gray-600 hover:bg-gray-100 lg:hidden"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>
            <button
              type="button"
              onClick={onGoHome}
              aria-label="图云首页"
              disabled={navigationLocked}
              className="hidden shrink-0 rounded-lg focus-visible:outline focus-visible:outline-blue-500 sm:block disabled:opacity-50"
            >
              <img src="/optimized/logo.webp" alt="" className="h-10 w-auto lg:h-12" />
            </button>

            <div className="user-menu relative min-w-0">
              <button
                type="button"
                ref={accountToggleRef}
                onClick={handleUserClick}
                aria-expanded={showUserMenu}
                aria-controls={accountId}
                className="flex max-w-full items-center gap-1.5 rounded-lg border border-blue-100 bg-blue-50 px-2 py-1 text-left hover:bg-blue-100 focus-visible:outline focus-visible:outline-blue-500 sm:px-3"
              >
                <User className="hidden h-4 w-4 shrink-0 text-blue-500 sm:block" aria-hidden="true" />
                <span className="min-w-0">
                  <span className="block whitespace-nowrap text-xs font-semibold text-gray-800 sm:text-sm">我的账户</span>
                  <span className="block max-w-[7rem] truncate whitespace-nowrap text-xs tabular-nums text-blue-700 sm:max-w-[12rem]" title={`剩余积分 ${creditsLabel}`}>
                    <span className="sr-only">剩余积分 </span>{creditsLabel} 积分
                  </span>
                </span>
                <ChevronDown className="h-3.5 w-3.5 shrink-0 text-gray-500" aria-hidden="true" />
              </button>
              {showUserMenu && (
                <section
                  id={accountId}
                  aria-label="账户详情"
                  className="fixed inset-x-2 top-16 max-h-[calc(100dvh-5rem)] overflow-y-auto rounded-xl border border-gray-200 bg-white shadow-lg sm:absolute sm:inset-x-auto sm:left-0 sm:top-full sm:mt-2 sm:w-80"
                >
                  <div className="border-b border-gray-100 p-4">
                    {isLoggedIn && (
                      <div className="mb-3 flex flex-wrap items-center gap-2">
                        <span className="font-semibold text-gray-900">{accountSummary?.nickname || '用户'}</span>
                        <span className="text-xs text-blue-600">{membershipLabel(accountSummary?.membershipType)}</span>
                        {accountSummary?.isTestUser && <span className="text-xs text-purple-600">测试用户</span>}
                      </div>
                    )}
                    <div className="rounded-lg bg-blue-50 p-3">
                      <div className="text-xs text-gray-600">剩余积分</div>
                      <div className="break-all text-lg font-bold tabular-nums text-blue-700">{creditsLabel}</div>
                      <div className="mt-1 text-xs text-gray-600">{monthlyUsageText}</div>
                    </div>
                    {isLoggedIn && (
                      <div className="mt-3 grid grid-cols-2 gap-2 text-sm">
                        <div className="rounded-lg bg-gray-50 p-2 text-center">
                          <div className="font-semibold">{monthlyLabel}</div>
                          <div className="text-xs text-gray-500">本月处理</div>
                        </div>
                        <div className="rounded-lg bg-gray-50 p-2 text-center">
                          <div className="font-semibold">{totalLabel}</div>
                          <div className="text-xs text-gray-500">总计处理</div>
                        </div>
                      </div>
                    )}
                  </div>
                  {isLoggedIn ? (
                    <div className="p-2">
                      {accountActions.map(({ label, icon: Icon, action }) => (
                        <button
                          key={label}
                          type="button"
                          onClick={() => openAccountAction(action)}
                          className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-gray-700 hover:bg-gray-100"
                        >
                          <Icon className="h-4 w-4" aria-hidden="true" />
                          {label}
                        </button>
                      ))}
                      {onLogout && (
                        <button
                          type="button"
                          onClick={() => openAccountAction(onLogout)}
                          disabled={navigationLocked}
                          className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-gray-700 hover:bg-gray-100 disabled:opacity-50"
                        >
                          <X className="h-4 w-4" aria-hidden="true" />
                          退出登录
                        </button>
                      )}
                    </div>
                  ) : (
                    <div className="p-3">
                      <button
                        type="button"
                        onClick={() => openAccountAction(onOpenLoginModal)}
                        className="w-full rounded-lg bg-blue-600 px-3 py-2 text-sm font-medium text-white hover:bg-blue-700"
                      >
                        去登录
                      </button>
                    </div>
                  )}
                </section>
              )}
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-1.5 sm:gap-3">
            <a
              href="https://jcnra80wsnt6.feishu.cn/wiki/Z3gyw5r6IiauObkUyo5cIaShniA?from=from_copylink"
              target="_blank"
              rel="noreferrer"
              className="hidden sm:inline-flex flex-col justify-center text-center px-3 py-1.5 md:px-4 md:py-2 rounded-lg border border-blue-200 bg-white text-xs md:text-sm font-semibold text-blue-600 hover:bg-blue-50 shadow-sm transition"
            >
              <span>使用教程</span>
              <span className="text-[11px] md:text-xs font-normal">(建议使用前阅读)</span>
            </a>
            <button
              onClick={() => setShowWechatModal(true)}
              aria-label="微信扫码"
              className="inline-flex items-center gap-1.5 rounded-lg bg-green-500 px-2 py-1.5 text-xs font-medium text-white shadow-sm transition hover:bg-green-600 sm:px-3 lg:text-sm"
            >
              <MessageCircle className="h-4 w-4" aria-hidden="true" />
              <span className="hidden sm:inline">微信扫码</span>
            </button>
            <div className="hidden xl:inline-flex items-center gap-2 rounded-xl bg-amber-50 border border-amber-200 text-amber-900 px-3 py-1.5 text-[11px] font-semibold shadow-sm">
              <Sparkles className="h-3.5 w-3.5 text-amber-500" />
              <span className="leading-tight">加管理员微信</span>
              <span className="text-[10px] font-medium bg-white/70 px-2 py-0.5 rounded-lg tracking-wide text-amber-700">
                多领取3试用积分
              </span>
            </div>
            {isLoggedIn && (
              <button
                onClick={onOpenPricingModal}
                className="bg-gradient-to-r from-blue-500 to-blue-600 hover:from-blue-600 hover:to-blue-700 text-white px-3 py-1.5 md:px-4 md:py-2 rounded-lg text-xs md:text-sm font-medium transition-all shadow-sm"
              >
                套餐充值
              </button>
            )}

            {isLoggedIn ? (
              <>
                <div className="flex items-center space-x-2 relative">
                  <div className="notification-menu">
                    <button
                      onClick={handleNotificationClick}
                      aria-label="通知"
                      aria-expanded={showNotifications}
                      className="relative p-1 text-gray-600 hover:text-gray-900 transition"
                    >
                      <Bell className="h-4 w-4 md:h-5 md:w-5" />
                      {unreadCount > 0 && (
                        <span className="absolute -top-1 -right-1 flex h-4 w-4 items-center justify-center rounded-full bg-red-500 text-[10px] font-medium text-white">
                          {unreadCount > 9 ? '9+' : unreadCount}
                        </span>
                      )}
                    </button>
                  </div>
                  {/* 通知下拉菜单 */}
                  {showNotifications && (
                    <div className="notification-menu-panel fixed inset-x-2 top-16 rounded-lg border border-gray-200 bg-white shadow-lg sm:absolute sm:inset-x-auto sm:right-0 sm:top-full sm:mt-2 sm:w-80">
                      <div className="p-4 border-b border-gray-200">
                        <h3 className="text-lg font-semibold text-gray-900">通知</h3>
                      </div>
                      <div className="max-h-96 overflow-y-auto">
                        <div className="p-4 space-y-3">
                          {notifications.length === 0 ? (
                            <div className="text-center text-sm text-gray-500 py-8">
                              暂无通知
                            </div>
                          ) : (
                            notifications.map((notification) => (
                              <div
                                key={notification.notificationId}
                                className={`${notification.isRead ? 'bg-gray-50 border-gray-200' : 'bg-blue-50 border-blue-200'} border rounded-lg p-3`}
                              >
                                <div className="flex items-start space-x-3">
                                  <div className="flex-shrink-0">
                                    <div className={`h-8 w-8 rounded-full flex items-center justify-center ${notification.isRead ? 'bg-gray-400' : 'bg-blue-500'}`}>
                                      <span className="text-white text-sm font-medium">
                                        {notification.type === 'system' ? '系' : '通'}
                                      </span>
                                    </div>
                                  </div>
                                  <div className="flex-1">
                                    <p className={`text-sm font-medium ${notification.isRead ? 'text-gray-700' : 'text-gray-900'}`}>
                                      {notification.title}
                                    </p>
                                    <p className="text-xs text-gray-600 mt-1">{notification.content}</p>
                                    <p className="text-xs text-gray-500 mt-2">
                                      {new Date(notification.createdAt).toLocaleString('zh-CN', {
                                        month: 'numeric',
                                        day: 'numeric',
                                        hour: '2-digit',
                                        minute: '2-digit',
                                      })}
                                    </p>
                                  </div>
                                </div>
                              </div>
                            ))
                          )}
                        </div>
                      </div>
                      <div className="p-3 border-t border-gray-200 text-center">
                        <button className="text-sm text-blue-600 hover:text-blue-700 font-medium">
                          查看全部通知
                        </button>
                      </div>
                    </div>
                  )}

                </div>
              </>
            ) : (
              <div className="flex items-center space-x-2 md:space-x-3">
                <button
                  onClick={onOpenLoginModal}
                  disabled={isAuthenticating}
                  className="flex items-center justify-center rounded-lg border border-blue-500 px-3 py-1.5 md:px-4 md:py-2 text-xs md:text-sm font-medium text-blue-600 transition hover:bg-blue-50 disabled:border-gray-300 disabled:text-gray-400"
                >
                  {isAuthenticating ? '登录中…' : '登录'}
                </button>
                {onRegister && (
                  <button
                    onClick={onRegister}
                    disabled={isAuthenticating}
                    className="flex items-center justify-center rounded-lg bg-blue-500 hover:bg-blue-600 px-3 py-1.5 md:px-4 md:py-2 text-xs md:text-sm font-medium text-white transition disabled:bg-gray-400"
                  >
                    {isAuthenticating ? '注册中…' : '注册'}
                  </button>
                )}
                {authError && (
                  <div className="hidden md:flex items-center space-x-1 text-xs text-red-500">
                    <AlertTriangle className="h-4 w-4" />
                    <span className="whitespace-nowrap">{authError}</span>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        {sidebarOpen && (
          <div className="fixed inset-0 z-40 bg-gray-900/50 lg:hidden" onClick={closeSidebar} aria-hidden="true" />
        )}
        <aside
          id={sidebarId}
          aria-label="工具栏"
          className={`${sidebarOpen ? 'flex' : 'hidden'} fixed inset-y-0 left-0 z-40 w-60 max-w-[85vw] shrink-0 flex-col border-r border-gray-200 bg-white lg:static lg:z-auto lg:flex lg:w-44 xl:w-48`}
        >
          <div className="flex shrink-0 items-center justify-between gap-2 border-b border-gray-100 px-4 py-3">
            <h2 className="text-sm font-semibold text-gray-900">AI 工具</h2>
            <button
              type="button"
              ref={sidebarCloseRef}
              onClick={closeSidebar}
              aria-label="关闭工具菜单"
              className="rounded-lg p-1.5 text-gray-500 hover:bg-gray-100 lg:hidden"
            >
              <X className="h-5 w-5" aria-hidden="true" />
            </button>
          </div>
          <nav aria-label="AI 工具" className="min-h-0 flex-1 space-y-1 overflow-y-auto overscroll-contain px-2 py-2">
            <button
              type="button"
              onClick={() => {
                onGoHome();
                closeSidebar();
              }}
              disabled={navigationLocked}
              aria-current={activeMethod === null ? 'page' : undefined}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2.5 text-left text-sm font-medium text-gray-700 hover:bg-gray-50 aria-[current=page]:bg-blue-50 aria-[current=page]:text-blue-700 disabled:opacity-50"
            >
              <LayoutGrid className="h-5 w-5 shrink-0" aria-hidden="true" />
              工具首页
            </button>
            {WORKSPACE_TOOLS.map((method) => {
              const { icon, title } = getProcessingMethodInfo(method);
              const isProcessing = processingMethods.includes(method);
              return (
                <button
                  key={method}
                  type="button"
                  onClick={() => {
                    onSelectMethod(method);
                    closeSidebar();
                  }}
                  disabled={navigationLocked}
                  aria-current={activeMethod === method ? 'page' : undefined}
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2.5 text-left text-sm font-medium text-gray-700 hover:bg-gray-50 aria-[current=page]:bg-blue-50 aria-[current=page]:text-blue-700 disabled:opacity-50"
                >
                  <img src={icon} alt="" className="h-5 w-5 shrink-0 rounded object-contain" />
                  <span>{title}</span>
                  {isProcessing && (
                    <span className="ml-auto shrink-0 rounded bg-amber-50 px-1 text-[10px] text-amber-800">处理中</span>
                  )}
                </button>
              );
            })}
          </nav>
        </aside>

        <main ref={workspaceRef} className="min-w-0 flex-1 lg:overflow-y-auto">
          {activeMethod ? children : (
            <section className="mx-auto max-w-4xl px-5 py-10 sm:px-10 lg:py-16">
              <div className="rounded-2xl border border-blue-100 bg-gradient-to-br from-white to-blue-50 p-6 shadow-sm sm:p-10">
                <div className="mb-4 inline-flex rounded-xl bg-blue-100 p-3 text-blue-600">
                  <Sparkles className="h-6 w-6" aria-hidden="true" />
                </div>
                <h1 className="text-2xl font-bold text-gray-900 sm:text-3xl">图云 AI 工具台</h1>
                <p className="mt-3 text-sm leading-6 text-gray-600 sm:text-base">
                  从工具菜单选择需要的功能，上传图片即可开始处理。
                </p>
                <button
                  type="button"
                  onClick={() => setSidebarOpen(true)}
                  className="mt-5 rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 lg:hidden"
                >
                  选择工具
                </button>
              </div>
              <div className="mt-5 grid gap-4 sm:grid-cols-2">
                <div className="rounded-xl border border-gray-200 bg-white p-4">
                  <h2 className="text-sm font-semibold text-gray-900">图片建议</h2>
                  <p className="mt-1 text-sm text-gray-600">建议使用清晰的原图，分辨率在 1024–2048 像素之间。</p>
                </div>
                <div className="rounded-xl border border-gray-200 bg-white p-4">
                  <h2 className="text-sm font-semibold text-gray-900">账户与记录</h2>
                  <p className="mt-1 text-sm text-gray-600">在顶部「我的账户」查看积分明细、历史记录及批量下载。</p>
                </div>
              </div>
            </section>
          )}
        </main>
      </div>

      {/* 历史记录弹窗 */}
      {showHistory && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black bg-opacity-50">
          <div className="bg-white rounded-lg w-full max-w-4xl h-4/5 flex flex-col">
            <div className="flex items-center justify-between p-4 border-b">
              <h2 className="text-lg font-semibold">历史记录</h2>
              <button
                onClick={() => setShowHistory(false)}
                className="text-gray-500 hover:text-gray-700"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="flex-1 overflow-hidden">
              {accessToken && (
                <HistoryList
                  accessToken={accessToken}
                  onTaskSelect={setSelectedTask}
                  refreshToken={historyRefreshToken}
                />
              )}
            </div>
          </div>
        </div>
      )}

      {/* 图片预览弹窗 */}
      {selectedTask && (
        <ImagePreview
          task={selectedTask}
          onClose={() => setSelectedTask(null)}
          accessToken={accessToken || ''}
        />
      )}

      {/* 批量下载弹窗 */}
      {showBatchDownload && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black bg-opacity-50">
          <div className="bg-white rounded-lg w-full max-w-4xl h-4/5 flex flex-col">
            <div className="flex items-center justify-between p-4 border-b">
              <h2 className="text-lg font-semibold">批量下载</h2>
              <button
                onClick={() => setShowBatchDownload(false)}
                className="text-gray-500 hover:text-gray-700"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <div className="flex-1 overflow-hidden p-4">
              {accessToken ? (
                <div className="flex flex-col h-full overflow-hidden">
                  <div className="text-center mb-6">
                    <Download className="h-16 w-16 text-gray-400 mx-auto mb-4" />
                    <h3 className="text-xl font-semibold text-gray-900 mb-2">批量下载功能</h3>
                    <p className="text-gray-600 max-w-md">
                      选择您要下载的历史记录图片，支持一次性下载多张图片。您可以按日期、类型或状态筛选记录。
                    </p>
                  </div>
                  <div className="w-full max-w-2xl flex-1 overflow-hidden">
                    <HistoryList
                      accessToken={accessToken}
                      onTaskSelect={setSelectedTask}
                      showBatchSelection={true}
                      refreshToken={historyRefreshToken}
                    />
                  </div>
                </div>
              ) : (
                <div className="flex flex-col items-center justify-center h-full">
                  <div className="text-center">
                    <div className="bg-yellow-50 border border-yellow-200 rounded-lg p-6 max-w-md">
                      <AlertTriangle className="h-12 w-12 text-yellow-500 mx-auto mb-4" />
                      <h3 className="text-lg font-semibold text-yellow-800 mb-2">需要登录</h3>
                      <p className="text-yellow-700 mb-4">
                        请先登录后再使用批量下载功能
                      </p>
                      <button
                        onClick={() => {
                          setShowBatchDownload(false);
                          onOpenLoginModal();
                        }}
                        className="bg-yellow-500 hover:bg-yellow-600 text-white px-4 py-2 rounded-lg font-medium transition-colors"
                      >
                        去登录
                      </button>
                    </div>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* 微信二维码弹窗 */}
      {showWechatModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black bg-opacity-50">
          <div className="bg-white rounded-lg w-80 max-w-sm shadow-2xl p-4">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-lg font-semibold text-gray-900">添加微信</h3>
              <button
                onClick={() => setShowWechatModal(false)}
                className="text-gray-500 hover:text-gray-700"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <p className="text-sm text-gray-600 mb-3">扫码添加微信，获取快速支持。</p>
            <div className="w-full flex justify-center">
              <img
                src="/qrcode.png"
                alt="微信二维码"
                className="w-48 h-48 object-contain rounded-lg border border-gray-200"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

export default HomeView;
