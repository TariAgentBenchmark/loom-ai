import React from 'react';
import { fireEvent, render, screen, within } from '@testing-library/react';
import HomeView from '@/components/HomeView';
import { DEFAULT_WORKSPACE_METHOD, processingMethodInfo } from '@/lib/processing';

jest.mock('@/components/HistoryList', () => function MockHistoryList() {
  return <div>测试历史列表</div>;
});
jest.mock('@/components/ImagePreview', () => function MockImagePreview() {
  return null;
});
jest.mock('@/lib/api', () => ({
  getNotifications: jest.fn().mockResolvedValue({ data: { notifications: [], unreadCount: 0 } }),
  markAllNotificationsRead: jest.fn(),
}));

const createProps = () => ({
  onSelectMethod: jest.fn(),
  activeMethod: DEFAULT_WORKSPACE_METHOD,
  onOpenPricingModal: jest.fn(),
  onOpenCreditHistory: jest.fn(),
  onOpenReferralModal: jest.fn(),
  onOpenAgentManager: jest.fn(),
  onLogout: jest.fn(),
  onOpenLoginModal: jest.fn(),
  isLoggedIn: true,
  isAuthenticating: false,
  accountSummary: { nickname: '验收账号', credits: 1234.5, monthlyProcessed: 3, totalProcessed: 9 },
});

describe('workspace layout', () => {
  it('lists only the tools and starts with extraction selected', () => {
    const props = createProps();
    const { rerender } = render(<HomeView {...props}><div>提花表单</div></HomeView>);
    expect(within(screen.getByRole('main')).getByText('提花表单')).toBeInTheDocument();
    const nav = screen.getByRole('navigation', { name: 'AI 工具' });
    expect(within(nav).getAllByRole('button')).toHaveLength(Object.keys(processingMethodInfo).length);
    expect(within(nav).queryByRole('button', { name: '工具首页' })).not.toBeInTheDocument();
    expect(within(nav).getByRole('button', { name: 'AI提取花型' })).toHaveAttribute('aria-current', 'page');
    for (const [key, tool] of Object.entries(processingMethodInfo)) {
      fireEvent.click(within(nav).getByRole('button', { name: tool.title }));
      expect(props.onSelectMethod).toHaveBeenLastCalledWith(key);
    }

    rerender(
      <HomeView {...props} activeMethod="prompt_edit" processingMethods={['extract_pattern']}>
        <div>改图表单</div>
      </HomeView>,
    );
    expect(within(nav).getByRole('button', { name: 'AI用嘴改图' })).toHaveAttribute('aria-current', 'page');
    expect(within(nav).getByRole('button', { name: /AI提取花型/ })).toHaveTextContent('处理中');
    expect(within(screen.getByRole('main')).getByText('改图表单')).toBeInTheDocument();
    fireEvent.click(within(nav).getByRole('button', { name: 'AI高清' }));
    expect(props.onSelectMethod).toHaveBeenLastCalledWith('upscale');
    fireEvent.click(screen.getByRole('button', { name: '图云：打开提取花型' }));
    expect(props.onSelectMethod).toHaveBeenLastCalledWith('extract_pattern');
  });

  it('keeps credits visible in the header and groups account actions under it', () => {
    const props = createProps();
    render(<HomeView {...props} hasAgentManagement />);
    const account = within(screen.getByRole('banner')).getByRole('button', { name: /我的账户.*剩余积分/ });
    expect(account).toHaveTextContent('1,234.50');
    fireEvent.click(account);
    const details = screen.getByRole('region', { name: '账户详情' });
    for (const label of ['充值积分', '积分明细', '查看历史', '批量下载', '代理管理', '我的邀请', '退出登录']) {
      expect(within(details).getByRole('button', { name: label })).toBeInTheDocument();
    }
    fireEvent.click(within(details).getByRole('button', { name: '积分明细' }));
    expect(props.onOpenCreditHistory).toHaveBeenCalledTimes(1);
    expect(account).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('region', { name: '账户详情' })).not.toBeInTheDocument();
  });

  it('opens and closes the mobile toolbox, including on selection and Escape', () => {
    const props = createProps();
    render(<HomeView {...props} />);
    const toggle = screen.getByRole('button', { name: '打开工具菜单' });
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('button', { name: '关闭工具菜单' })).toHaveFocus();
    expect(document.body.style.overflow).toBe('hidden');
    fireEvent.click(screen.getByRole('button', { name: 'AI扩图' }));
    expect(props.onSelectMethod).toHaveBeenCalledWith('expand_image');
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(document.body.style.overflow).toBe('');
    fireEvent.click(toggle);
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(toggle).toHaveFocus();
  });

  it('keeps navigation inert during task submission or image preparation', () => {
    const props = createProps();
    render(<HomeView {...props} activeMethod="prompt_edit" navigationLocked />);
    const next = screen.getByRole('button', { name: 'AI高清' });
    expect(next).toBeDisabled();
    fireEvent.click(next);
    expect(props.onSelectMethod).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: '图云：打开提取花型' })).toBeDisabled();
  });

  it('shows a login action instead of account shortcuts to guests', () => {
    const props = createProps();
    render(<HomeView {...props} isLoggedIn={false} accountSummary={undefined} />);
    fireEvent.click(screen.getByRole('button', { name: /我的账户/ }));
    const details = screen.getByRole('region', { name: '账户详情' });
    expect(within(details).queryByRole('button', { name: '积分明细' })).not.toBeInTheDocument();
    fireEvent.click(within(details).getByRole('button', { name: '去登录' }));
    expect(props.onOpenLoginModal).toHaveBeenCalledTimes(1);
  });
});
