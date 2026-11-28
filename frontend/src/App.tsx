import React, { useState, useEffect, useCallback } from 'react';
import { Navigation } from './components/Navigation';
import { VoiceWorkspace } from './pages/VoiceWorkspace';
import { Orders } from './pages/Orders';
import { Inventory } from './pages/Inventory';
import { Customers } from './pages/Customers';
import { Approvals } from './pages/Approvals';
import { TallySync } from './pages/TallySync';
import { Dashboard } from './pages/Dashboard';
import { Settings } from './pages/Settings';
import { WalkthroughModal } from './components/WalkthroughModal';
import { MobileMenuModal } from './components/MobileMenuModal';
import { User, Warehouse } from './types';
import { fetchWarehouses, fetchDemoUsers, fetchApprovals, fetchTallyQueue } from './services/api';
import { Language } from './services/i18n';
import { ScreenId } from './config/navigation';

export const App: React.FC = () => {
  const [currentTab, setCurrentTab] = useState<ScreenId>('dashboard');
  const [currentLang, setCurrentLang] = useState<Language>('hinglish');
  const [isWalkthroughOpen, setIsWalkthroughOpen] = useState<boolean>(false);
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState<boolean>(false);

  const [warehouses, setWarehouses] = useState<Warehouse[]>([]);
  const [selectedWarehouse, setSelectedWarehouse] = useState<Warehouse | null>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [currentUser, setCurrentUser] = useState<User>({
    id: 1,
    username: 'operator',
    full_name: 'Rajesh Kumar',
    role: 'operator',
    is_active: true
  });
  const [sessionToken, setSessionToken] = useState<string | null>(null);
  const [sessionExpiredBanner, setSessionExpiredBanner] = useState<boolean>(false);

  const [pendingApprovalsCount, setPendingApprovalsCount] = useState<number>(0);
  const [pendingTallyCount, setPendingTallyCount] = useState<number>(0);
  const [orderQueryFromStock, setOrderQueryFromStock] = useState<string | undefined>(undefined);

  const refreshBadges = useCallback(() => {
    fetchApprovals('PENDING')
      .then(res => setPendingApprovalsCount(res.length))
      .catch(() => {});

    fetchTallyQueue()
      .then(res => setPendingTallyCount(res.filter(t => t.status === 'PENDING' || t.status === 'FAILED').length))
      .catch(() => {});
  }, []);

  useEffect(() => {
    fetchWarehouses()
      .then(whs => {
        setWarehouses(whs);
        if (whs.length > 0) setSelectedWarehouse(whs[0]);
      })
      .catch(console.error);

    fetchDemoUsers()
      .then(uList => {
        setUsers(uList);
        const op = uList.find(u => u.role === 'operator');
        if (op) setCurrentUser(op);
      })
      .catch(console.error);

    refreshBadges();
  }, [refreshBadges]);

  const handleTabChange = (tab: ScreenId | 'menu') => {
    if (tab === 'menu') {
      setIsMobileMenuOpen(true);
    } else {
      setCurrentTab(tab);
    }
  };

  const handleStartOrderForProduct = (_sku: string, _brand: string, model: string) => {
    setOrderQueryFromStock(`Sharma Traders ke liye 50 pieces ${model} ka order banao`);
    setCurrentTab('voice');
  };

  const handleUserChange = (user: User, token?: string) => {
    setCurrentUser(user);
    if (token) setSessionToken(token);
    setSessionExpiredBanner(false);
  };

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A] flex flex-col font-sans">
      <Navigation
        currentTab={currentTab}
        onTabChange={handleTabChange}
        currentUser={currentUser}
        onUserChange={(u) => handleUserChange(u)}
        allUsers={users}
        warehouses={warehouses}
        selectedWarehouse={selectedWarehouse}
        onWarehouseChange={(wh) => setSelectedWarehouse(wh)}
        pendingApprovalsCount={pendingApprovalsCount}
        pendingTallyCount={pendingTallyCount}
        currentLang={currentLang}
        onLangChange={setCurrentLang}
        onOpenHelp={() => setIsWalkthroughOpen(true)}
      />

      {sessionExpiredBanner && (
        <div className="bg-amber-50 border-b border-amber-200 px-4 py-2 text-xs text-amber-900 font-bold text-center">
          Session expired — active voice draft preserved. Please re-authenticate in Settings.
        </div>
      )}

      {/* Strictly 8 Screens: Dashboard, Voice Workspace, Orders, Inventory, Customers, Approvals, Tally Sync, Settings */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-5">
        {currentTab === 'dashboard' && (
          <Dashboard
            currentUser={currentUser}
            selectedWarehouse={selectedWarehouse}
            currentLang={currentLang}
            onNavigateToVoice={() => setCurrentTab('voice')}
            onNavigateToApprovals={() => setCurrentTab('approvals')}
            onNavigateToTally={() => setCurrentTab('tally')}
            onNavigateToInventory={() => setCurrentTab('inventory')}
            onNavigateToOrders={() => setCurrentTab('orders')}
            onOpenHelp={() => setIsWalkthroughOpen(true)}
          />
        )}

        {currentTab === 'voice' && (
          <VoiceWorkspace
            currentUser={currentUser}
            warehouses={warehouses}
            selectedWarehouse={selectedWarehouse}
            onOrderCreated={() => refreshBadges()}
            onNavigateToOrders={() => setCurrentTab('orders')}
            onNavigateToApprovals={() => setCurrentTab('approvals')}
            initialProductQuery={orderQueryFromStock}
            onConsumeInitialQuery={() => setOrderQueryFromStock(undefined)}
          />
        )}

        {currentTab === 'orders' && (
          <Orders
            currentUser={currentUser}
            onOrdersUpdated={refreshBadges}
          />
        )}

        {currentTab === 'inventory' && (
          <Inventory
            warehouses={warehouses}
            selectedWarehouse={selectedWarehouse}
            onStartOrderForProduct={handleStartOrderForProduct}
          />
        )}

        {currentTab === 'customers' && <Customers />}

        {currentTab === 'approvals' && (
          <Approvals
            currentUser={currentUser}
            onRefreshCount={refreshBadges}
          />
        )}

        {currentTab === 'tally' && <TallySync />}

        {currentTab === 'settings' && (
          <Settings
            warehouses={warehouses}
            users={users}
            currentUser={currentUser}
            onUserChange={handleUserChange}
            sessionToken={sessionToken}
            onSessionExpired={() => setSessionExpiredBanner(true)}
          />
        )}
      </main>

      <WalkthroughModal
        isOpen={isWalkthroughOpen}
        onClose={() => setIsWalkthroughOpen(false)}
        currentLang={currentLang}
      />

      <MobileMenuModal
        isOpen={isMobileMenuOpen}
        onClose={() => setIsMobileMenuOpen(false)}
        onSelectTab={(tab) => setCurrentTab(tab)}
        currentUser={currentUser}
        currentLang={currentLang}
        pendingApprovalsCount={pendingApprovalsCount}
        pendingTallyCount={pendingTallyCount}
      />

      <footer className="bg-white border-t border-slate-200 py-3.5 mt-auto hidden sm:block">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between text-xs text-slate-500 gap-2">
          <div className="flex items-center space-x-2">
            <span className="font-extrabold text-slate-800">MandiFlow OS v1.0.0</span>
            <span>•</span>
            <span>Delhi NCR Lighting & Electrical Wholesale Voice Platform</span>
          </div>
          <div>
            <span>Theme: Light B2B SaaS • Simulated Tally XML Broker</span>
          </div>
        </div>
      </footer>
    </div>
  );
};

export default App;
