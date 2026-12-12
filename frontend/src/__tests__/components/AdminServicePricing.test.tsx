import React from 'react';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import AdminServicePricing from '@/components/AdminServicePricing';
import { adminGetServicePrices, adminUpdateServiceVariantPrice, type AdminServiceVariant } from '@/lib/api';

jest.mock('@/contexts/AdminAuthContext', () => ({ useAdminAccessToken: () => 'admin-token' }));
jest.mock('@/lib/api', () => ({
  adminGetServicePrices: jest.fn(),
  adminUpdateServicePrice: jest.fn(),
  adminUpdateServiceVariantPrice: jest.fn(),
}));

const derivedPrice: AdminServiceVariant = {
  id: 17,
  variantKey: 'tuzi_banana_8k',
  variantName: '多功能模型 8K',
  defaultPriceLabel: '对应 4K 积分的 2 倍',
  priceCredits: null,
  effectivePriceCredits: 3,
  inheritsPrice: true,
  active: true,
};

it('shows the derived default, then saves and clears an independent price', async () => {
  (adminGetServicePrices as jest.Mock).mockResolvedValue({ data: { services: [{
    serviceId: 'prompt_edit', serviceKey: 'prompt_edit', serviceName: 'AI用嘴改图',
    priceCredits: 1.2, active: true, variants: [derivedPrice],
  }] } });
  const update = adminUpdateServiceVariantPrice as jest.Mock;
  update.mockResolvedValueOnce({ data: { variant: {
    ...derivedPrice, priceCredits: 2.37, effectivePriceCredits: 2.37, inheritsPrice: false,
  } } });
  update.mockResolvedValueOnce({ data: { variant: derivedPrice } });
  render(<AdminServicePricing />);
  const variantRow = await screen.findByRole('row', { name: /多功能模型 8K/ });
  expect(within(variantRow).getByText('3 积分')).toBeInTheDocument();
  expect(within(variantRow).getByText('对应 4K 积分的 2 倍')).toBeInTheDocument();
  fireEvent.click(within(variantRow).getByRole('button', { name: '编辑' }));
  const price = screen.getByRole('spinbutton', { name: '积分价格' });
  expect(price).toBeEnabled();
  expect(price).toHaveValue(null);
  fireEvent.change(price, { target: { value: '2.37' } });
  fireEvent.click(screen.getByRole('button', { name: '保存' }));
  await waitFor(() => expect(update).toHaveBeenLastCalledWith('prompt_edit', 'tuzi_banana_8k', expect.objectContaining({priceCredits: 2.37, inheritPrice: false}), 'admin-token'));
  expect(await within(variantRow).findByText('2.37 积分')).toBeInTheDocument();

  fireEvent.click(within(variantRow).getByRole('button', { name: '编辑' }));
  fireEvent.change(screen.getByRole('spinbutton', { name: '积分价格' }), { target: { value: '' } });
  fireEvent.click(screen.getByRole('button', { name: '保存' }));
  await waitFor(() => expect(update).toHaveBeenLastCalledWith('prompt_edit', 'tuzi_banana_8k', expect.objectContaining({priceCredits: null, inheritPrice: true}), 'admin-token'));
  expect(await within(variantRow).findByText('3 积分')).toBeInTheDocument();
});
