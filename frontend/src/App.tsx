import React, { useState, useEffect } from 'react';
import { Navigation } from './components/Navigation';
import { OperatorHome } from './pages/OperatorHome';
import { VoiceWorkspace } from './pages/VoiceWorkspace';
import { StockDekho } from './pages/StockDekho';
import { Orders } from './pages/Orders';
import { Inventory } from './pages/Inventory';
import { Customers } from './pages/Customers';
import { Approvals } from './pages/Approvals';
import { TallySync } from './pages/TallySync';
import { BusinessOnboarding } from './pages/BusinessOnboarding';
import { Dashboard } from './pages/Dashboard';
import { Settings } from './pages/Settings';
import { WalkthroughModal } from './components/WalkthroughModal';
import { MobileMenuModal } from './components/MobileMenuModal';
import { User, Warehouse, Order } from './types';
import { fetchWarehouses, fetchDemoUsers, fetchApprovals, fetchTallyQueue } from './services/api';
import { Language } from './services/i18n';

export const App: React.FC = () => {
  const [currentTab, setCurrentTab] = useState<string>('home');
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

  const [pendingApprovalsCount, setPendingApprovalsCount] = useState<number>(0);
  const [pendingTallyCount, setPendingTallyCount] = useState<number>(0);
  const [orderQueryFromStock, setOrderQueryFromStock] = useState<string | undefined>(undefined);

  const refreshBadges = () => {
    fetchApprovals('PENDING')
      .then(res => setPendingApprovalsCount(res.length))
      .catch(() => {});

    fetchTallyQueue()
      .then(res => setPendingTallyCount(res.filter(t => t.status === 'PENDING' || t.status === 'FAILED').length))
      .catch(() => {});
  };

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
  }, []);

  const handleTabChange = (tab: string) => {
    if (tab === 'menu') {
      setIsMobileMenuOpen(true);
    } else {
      setCurrentTab(tab);
    }
  };

  const handleStartOrderForProduct = (sku: string, _brand: string, model: string) => {
    setOrderQueryFromStock(`Sharma Traders ke liye 50 pieces ${model} ka order banao`);
    setCurrentTab('voice');
  };

  return (
    <div className="min-h-screen bg-[#F8FAFC] text-[#0F172A] flex flex-col font-sans">
      {/* Top Navigation */}
      <Navigation
        currentTab={currentTab}
        onTabChange={handleTabChange}
        currentUser={currentUser}
        onUserChange={(user) => setCurrentUser(user)}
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

      {/* Main Content Area */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-5">
        {currentTab === 'home' && (
          <OperatorHome
            currentUser={currentUser}
            selectedWarehouse={selectedWarehouse}
            onNavigateToVoice={() => setCurrentTab('voice')}
            onNavigateToStock={() => setCurrentTab('stock')}
            onNavigateToOrders={() => setCurrentTab('orders')}
            onOpenHelp={() => setIsWalkthroughOpen(true)}
            currentLang={currentLang}
            onLangChange={setCurrentLang}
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
          />
        )}

        {currentTab === 'stock' && (
          <StockDekho
            warehouses={warehouses}
            selectedWarehouse={selectedWarehouse}
            onStartOrderForProduct={handleStartOrderForProduct}
            currentLang={currentLang}
          />
        )}

        {currentTab === 'orders' && <Orders />}

        {currentTab === 'inventory' && (
          <Inventory
            warehouses={warehouses}
            selectedWarehouse={selectedWarehouse}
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

        {currentTab === 'onboarding' && <BusinessOnboarding />}

        {currentTab === 'dashboard' && (
          <Dashboard
            onNavigateToVoice={() => setCurrentTab('voice')}
            onNavigateToApprovals={() => setCurrentTab('approvals')}
            onNavigateToTally={() => setCurrentTab('tally')}
            onNavigateToInventory={() => setCurrentTab('inventory')}
          />
        )}

        {currentTab === 'settings' && (
          <Settings
            warehouses={warehouses}
            users={users}
            currentUser={currentUser}
            onUserChange={(u) => setCurrentUser(u)}
          />
        )}
      </main>

      {/* Guided Walkthrough Modal */}
      <WalkthroughModal
        isOpen={isWalkthroughOpen}
        onClose={() => setIsWalkthroughOpen(false)}
        currentLang={currentLang}
      />

      {/* Mobile Menu Modal */}
      <MobileMenuModal
        isOpen={isMobileMenuOpen}
        onClose={() => setIsMobileMenuOpen(false)}
        onSelectTab={(tab) => setCurrentTab(tab)}
        currentUser={currentUser}
        pendingApprovalsCount={pendingApprovalsCount}
        pendingTallyCount={pendingTallyCount}
      />

      {/* Footer */}
      <footer className="bg-white border-t border-slate-200 py-3.5 mt-auto hidden sm:block">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between text-xs text-slate-500 gap-2">
          <div className="flex items-center space-x-2">
            <span className="font-extrabold text-slate-800">MandiFlow OS v1.0.0</span>
            <span>•</span>
            <span>Delhi NCR Electrical Wholesale Voice OS</span>
          </div>
          <div className="flex items-center space-x-3">
            <span>Bawana • Bhagirath Palace • Noida</span>
            <span>•</span>
            <span className="font-semibold text-blue-600">Simulated Tally Prime XML Broker</span>
          </div>
        </div>
      </footer>
    </div>
  );
};

export default App;
