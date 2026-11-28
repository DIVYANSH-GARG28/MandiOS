export type Language = 'hinglish' | 'hindi' | 'english';

export interface Translations {
  naya_order: string;
  naya_order_sub: string;
  stock_dekho: string;
  stock_dekho_sub: string;
  mere_orders: string;
  mere_orders_sub: string;
  help: string;
  order_boliye: string;
  product_chuniye: string;
  stock_kam_hai: string;
  malik_permission: string;
  order_ban_gaya: string;
  confirm_order: string;
  reset: string;
  product: string;
  customer: string;
  quantity: string;
  godown: string;
  amount: string;
  permission: string;
  order: string;
  wispr_tip: string;
  voice_or_type: string;
  pieces_available: string;
  credit_verified: string;
  limit_exceeded: string;
  ask_owner_permission: string;
  tap_to_speak: string;
  listening: string;
}

export const translations: Record<Language, Translations> = {
  hinglish: {
    naya_order: 'Naya Order',
    naya_order_sub: 'Bolkar ya type karke order banayein',
    stock_dekho: 'Stock Dekho',
    stock_dekho_sub: 'Kisi bhi godown ka maal check karein',
    mere_orders: 'Mere Orders',
    mere_orders_sub: 'Pehle banaye hue orders aur status',
    help: 'Madad',
    order_boliye: 'Namaste! Apna order boliye.',
    product_chuniye: 'Kaunsa product chahiye? Option chunein.',
    stock_kam_hai: 'Stock kam hai. Partial order ya doosra godown?',
    malik_permission: 'Limit se zyada hai. Malik ki permission chahiye.',
    order_ban_gaya: 'Badhaai ho! Order successfully ban gaya.',
    confirm_order: 'Confirm Order (Pakka Karein)',
    reset: 'Shuru Se Karein',
    product: 'Product',
    customer: 'Customer / Dealer',
    quantity: 'Quantity (Pieces/Cartons)',
    godown: 'Godown',
    amount: 'Rupaye (Total Amount)',
    permission: 'Malik Ki Permission',
    order: 'Sales Order',
    wispr_tip: 'Wispr Flow tip: App mein Hinglish select karein aur command field mein dictate karein.',
    voice_or_type: 'Hinglish mein boliye ya neeche type karein...',
    pieces_available: 'pieces available hain',
    credit_verified: 'Credit verified hai',
    limit_exceeded: 'Credit limit se zyada hai',
    ask_owner_permission: 'Malik Se Permission Mangein',
    tap_to_speak: 'Bolne ke liye Mic dabayein',
    listening: 'Suniye... Bolna band hone par rukega',
  },
  hindi: {
    naya_order: 'नया ऑर्डर',
    naya_order_sub: 'बोलकर या लिखकर नया ऑर्डर बनाएं',
    stock_dekho: 'स्टॉक देखें',
    stock_dekho_sub: 'गोदाम में उपलब्ध माल की जांच करें',
    mere_orders: 'मेरे ऑर्डर्स',
    mere_orders_sub: 'हाल ही में बनाए गए सभी ऑर्डर्स',
    help: 'सहायता',
    order_boliye: 'नमस्ते! अपना ऑर्डर बोलिए।',
    product_chuniye: 'कौन सा सामान चाहिए? विकल्प चुनें।',
    stock_kam_hai: 'स्टॉक कम है। आंशिक ऑर्डर या दूसरा गोदाम?',
    malik_permission: 'उधार सीमा पार। मालिक की मंज़ूरी आवश्यक।',
    order_ban_gaya: 'बधाई हो! ऑर्डर सफलतापूर्वक दर्ज हो गया।',
    confirm_order: 'ऑर्डर पक्का करें',
    reset: 'पुनः शुरू करें',
    product: 'सामान (प्रोडक्ट)',
    customer: 'दुकानदार / ग्राहक',
    quantity: 'संख्या (पीस/कार्टन)',
    godown: 'गोदाम',
    amount: 'कुल राशि (रुपये)',
    permission: 'मालिक की मंज़ूरी',
    order: 'बिक्री ऑर्डर',
    wispr_tip: 'विस्पर फ्लो युक्ति: हिंग्लिश भाषा चुनें और सीधे बोलें।',
    voice_or_type: 'यहाँ बोलें या कीबोर्ड से टाइप करें...',
    pieces_available: 'पीस उपलब्ध हैं',
    credit_verified: 'उधार सीमा सत्यापित है',
    limit_exceeded: 'उधार सीमा से अधिक',
    ask_owner_permission: 'मालिक से मंज़ूरी मांगें',
    tap_to_speak: 'बोलने के लिए माइक दबाएं',
    listening: 'सुन रहे हैं... बोलना बंद होने पर रुकेगा',
  },
  english: {
    naya_order: 'New Order',
    naya_order_sub: 'Create order with voice or typing',
    stock_dekho: 'Check Stock',
    stock_dekho_sub: 'Inspect available stock across godowns',
    mere_orders: 'My Orders',
    mere_orders_sub: 'Recent sales orders & status',
    help: 'Help',
    order_boliye: 'Namaste! Please state your order.',
    product_chuniye: 'Which product variant is required? Select option.',
    stock_kam_hai: 'Insufficient stock. Select partial quantity or alternative godown.',
    malik_permission: 'Credit limit exceeded. Owner authorization required.',
    order_ban_gaya: 'Order successfully created!',
    confirm_order: 'Confirm Order (Commit Transaction)',
    reset: 'Reset Draft',
    product: 'Product',
    customer: 'Customer',
    quantity: 'Quantity',
    godown: 'Godown',
    amount: 'Total Amount',
    permission: 'Owner Authorization',
    order: 'Sales Order',
    wispr_tip: 'Wispr Flow tip: Select Hinglish language mode in Wispr Flow to transcribe accurately.',
    voice_or_type: 'Speak in Hindi/English or type here...',
    pieces_available: 'pieces available',
    credit_verified: 'Credit verified',
    limit_exceeded: 'Credit limit exceeded',
    ask_owner_permission: 'Request Owner Approval',
    tap_to_speak: 'Tap Mic to Speak',
    listening: 'Listening... Stop speaking to submit',
  }
};
