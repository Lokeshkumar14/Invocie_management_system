import React, { useState, useEffect } from 'react';
import { useNavigate, useParams, useLocation } from 'react-router-dom';
import {
  Box,
  Card,
  CardContent,
  Typography,
  Grid,
  TextField,
  MenuItem,
  Button,
  IconButton,
  Divider,
  Snackbar,
  Alert,
  CircularProgress,
  Chip,
  Paper,
  Tabs,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Tooltip,
  Select,
  InputAdornment,
  Stack,
  useTheme,
  useMediaQuery,
  FormControlLabel,
  Switch
} from '@mui/material';
import {
  Add,
  Delete,
  Save,
  Download,
  Edit,
  Search,
  CheckCircle,
  Cancel,
  HourglassEmpty,
  TableChart,
  AddCircleOutline,
  Business,
  LocalOffer,
  Refresh
} from '@mui/icons-material';
import api from '../services/api';

const FABRIC_OPTIONS = [
  '2 Thread French Terry',
  'Single Jersey',
  '3 Thread Fleece',
  'Single Tuck Pique',
  'Interlock',
  'Custom Fabric'
];

const UNIT_OPTIONS = ['kg', 'Meters', 'Pcs', 'Rolls'];

const Quotations = ({ defaultTab = 0 }) => {
  const { id } = useParams();
  const location = useLocation();
  const navigate = useNavigate();
  const theme = useTheme();
  const isMobile = useMediaQuery(theme.breakpoints.down('sm'));

  // Active Tab: 0 = Form (Create/Edit), 1 = History
  const [activeTab, setActiveTab] = useState(defaultTab);
  const [editingId, setEditingId] = useState(id || null);

  // Common State
  const [toast, setToast] = useState({ open: false, message: '', severity: 'success' });
  const [existingCustomers, setExistingCustomers] = useState([]);

  // ================= FORM STATE =================
  const [useManualCustomer, setUseManualCustomer] = useState(true);
  const [selectedCustomerId, setSelectedCustomerId] = useState('');
  const [customerName, setCustomerName] = useState('');
  const [customerAddress, setCustomerAddress] = useState('');
  const [customerGst, setCustomerGst] = useState('');

  const [quotationNumber, setQuotationNumber] = useState('');
  const [quotationDate, setQuotationDate] = useState(new Date().toISOString().split('T')[0]);
  const [validUntil, setValidUntil] = useState('');
  const [paymentTerms, setPaymentTerms] = useState('Payment within 30 days from quotation date');
  const [jobWorkDescription, setJobWorkDescription] = useState('Knitting Job Work Rate Quotation');
  const [remarks, setRemarks] = useState('');
  const [status, setStatus] = useState('pending');

  const [items, setItems] = useState([
    {
      fabric_type: '2 Thread French Terry',
      custom_fabric: '',
      quantity: 500,
      rate: 45,
      dia: '30"',
      gauge: '24 GG',
      unit: 'kg',
      amount: 22500
    }
  ]);

  const [formLoading, setFormLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  // ================= HISTORY STATE =================
  const [quotations, setQuotations] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [downloadingId, setDownloadingId] = useState(null);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');

  // Sync tab with route
  useEffect(() => {
    if (id) {
      setEditingId(id);
      setActiveTab(0);
      loadQuotationForEdit(id);
    } else if (location.pathname.includes('/history')) {
      setActiveTab(1);
    } else if (location.pathname.includes('/create')) {
      setActiveTab(0);
    }
  }, [id, location.pathname]);

  useEffect(() => {
    fetchCustomers();
    fetchQuotations();
  }, []);

  useEffect(() => {
    fetchQuotations();
  }, [statusFilter, search]);

  const showToast = (message, severity = 'success') => {
    setToast({ open: true, message, severity });
  };

  const fetchCustomers = async () => {
    try {
      const res = await api.get('/customers');
      setExistingCustomers(res.data);
    } catch (err) {
      console.error(err);
    }
  };

  const fetchQuotations = async () => {
    setHistoryLoading(true);
    try {
      let url = '/quotations?';
      if (statusFilter) url += `status=${statusFilter}&`;
      if (search) url += `search=${encodeURIComponent(search)}&`;

      const res = await api.get(url);
      setQuotations(res.data);
    } catch (err) {
      console.error(err);
      showToast('Failed to load quotation history', 'error');
    } finally {
      setHistoryLoading(false);
    }
  };

  const loadQuotationForEdit = async (quoteId) => {
    setFormLoading(true);
    try {
      const res = await api.get(`/quotations/${quoteId}`);
      const data = res.data;
      setQuotationNumber(data.quotation_number || '');
      setQuotationDate(data.quotation_date || new Date().toISOString().split('T')[0]);
      setValidUntil(data.valid_until || '');

      if (data.customer_id) {
        setSelectedCustomerId(data.customer_id);
        setUseManualCustomer(false);
      } else {
        setUseManualCustomer(true);
      }

      setCustomerName(data.customer_name || data.customer?.company_name || '');
      setCustomerAddress(data.customer_address || data.customer?.address || '');
      setCustomerGst(data.customer_gst || data.customer?.gst_number || '');

      setPaymentTerms(data.payment_terms || '');
      setJobWorkDescription(data.job_work_description || '');
      setRemarks(data.remarks || '');

      const rawStatus = data.status || 'pending';
      const normStatus = ['approved', 'rejected', 'pending'].includes(rawStatus)
        ? rawStatus
        : (rawStatus === 'converted' || rawStatus === 'accepted' ? 'approved' : 'pending');
      setStatus(normStatus);

      if (data.items && data.items.length > 0) {
        setItems(
          data.items.map((it) => {
            const pName = it.product_name || it.product?.product_name || '2 Thread French Terry';
            const isStandard = FABRIC_OPTIONS.includes(pName);
            return {
              fabric_type: isStandard ? pName : 'Custom Fabric',
              custom_fabric: isStandard ? '' : pName,
              quantity: it.quantity || 1,
              rate: it.rate || 0,
              dia: it.dia || '30"',
              gauge: it.gauge || '24 GG',
              unit: it.product?.unit || 'kg',
              amount: it.amount || (it.quantity * it.rate) || 0
            };
          })
        );
      }
    } catch (err) {
      console.error(err);
      showToast('Failed to load quotation details', 'error');
    } finally {
      setFormLoading(false);
    }
  };

  const resetForm = () => {
    setEditingId(null);
    setQuotationNumber('');
    setQuotationDate(new Date().toISOString().split('T')[0]);
    setValidUntil('');
    setCustomerName('');
    setCustomerAddress('');
    setCustomerGst('');
    setSelectedCustomerId('');
    setUseManualCustomer(true);
    setPaymentTerms('Payment within 30 days from quotation date');
    setJobWorkDescription('Knitting Job Work Rate Quotation');
    setRemarks('');
    setStatus('pending');
    setItems([
      {
        fabric_type: '2 Thread French Terry',
        custom_fabric: '',
        quantity: 500,
        rate: 45,
        dia: '30"',
        gauge: '24 GG',
        unit: 'kg',
        amount: 22500
      }
    ]);
  };

  const handleCustomerSelect = (custId) => {
    setSelectedCustomerId(custId);
    const cust = existingCustomers.find((c) => c.id === parseInt(custId));
    if (cust) {
      setCustomerName(cust.company_name);
      setCustomerAddress(cust.address || '');
      setCustomerGst(cust.gst_number || '');
    }
  };

  const handleItemChange = (index, field, value) => {
    const newItems = [...items];
    const item = { ...newItems[index], [field]: value };
    const qty = parseFloat(item.quantity) || 0;
    const rate = parseFloat(item.rate) || 0;
    item.amount = Math.round(qty * rate * 100) / 100;
    newItems[index] = item;
    setItems(newItems);
  };

  const addItemRow = () => {
    setItems([
      ...items,
      {
        fabric_type: 'Single Jersey',
        custom_fabric: '',
        quantity: 500,
        rate: 45,
        dia: '30"',
        gauge: '24 GG',
        unit: 'kg',
        amount: 22500
      }
    ]);
  };

  const removeItemRow = (index) => {
    if (items.length === 1) {
      showToast('At least one fabric item is required', 'warning');
      return;
    }
    setItems(items.filter((_, i) => i !== index));
  };

  const calculateTotals = () => {
    const subtotal = items.reduce((sum, item) => sum + (parseFloat(item.amount) || 0), 0);
    return {
      subtotal: subtotal.toFixed(2),
      grandTotal: Math.round(subtotal).toFixed(2)
    };
  };

  const handleFormSubmit = async (e) => {
    e.preventDefault();
    if (useManualCustomer && !customerName.trim()) {
      showToast('Please enter Customer / Company Name', 'error');
      return;
    }
    if (!useManualCustomer && !selectedCustomerId) {
      showToast('Please select a customer', 'error');
      return;
    }

    setSubmitting(true);
    const formattedItems = items.map((it) => {
      const finalFabricName = it.fabric_type === 'Custom Fabric' ? (it.custom_fabric || 'Custom Fabric') : it.fabric_type;
      return {
        product_name: finalFabricName,
        quantity: parseFloat(it.quantity) || 1,
        rate: parseFloat(it.rate) || 0,
        dia: String(it.dia || '30"'),
        gauge: String(it.gauge || '24 GG')
      };
    });

    const payload = {
      quotation_number: quotationNumber.trim() || undefined,
      quotation_date: quotationDate,
      valid_until: validUntil || undefined,
      customer_id: useManualCustomer ? undefined : parseInt(selectedCustomerId),
      customer_name: customerName.trim(),
      customer_address: customerAddress.trim(),
      customer_gst: customerGst.trim(),
      quotation_type: 'tax_invoice',
      payment_terms: paymentTerms,
      job_work_description: jobWorkDescription,
      remarks: remarks,
      status: status,
      items: formattedItems
    };

    try {
      if (editingId) {
        await api.put(`/quotations/${editingId}`, payload);
        showToast('Quotation updated successfully!', 'success');
      } else {
        await api.post('/quotations', payload);
        showToast('Quotation estimate saved successfully!', 'success');
      }
      resetForm();
      fetchQuotations();
      setActiveTab(1);
    } catch (err) {
      console.error(err);
      const msg = err.response?.data?.detail || 'Failed to save quotation';
      showToast(msg, 'error');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDownloadPdf = async (quotation) => {
    setDownloadingId(quotation.id);
    try {
      const res = await api.get(`/quotations/${quotation.id}/pdf`, {
        responseType: 'blob'
      });
      const url = window.URL.createObjectURL(new Blob([res.data], { type: 'application/pdf' }));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `Quotation_${quotation.quotation_number}.pdf`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      showToast('PDF downloaded successfully!', 'success');
    } catch (err) {
      console.error(err);
      showToast('Failed to download PDF', 'error');
    } finally {
      setDownloadingId(null);
    }
  };

  const handleDelete = async (idToDelete) => {
    if (!window.confirm('Are you sure you want to delete this quotation?')) return;
    try {
      await api.delete(`/quotations/${idToDelete}`);
      setQuotations(quotations.filter((q) => q.id !== idToDelete));
      showToast('Quotation deleted successfully', 'success');
    } catch (err) {
      console.error(err);
      showToast('Failed to delete quotation', 'error');
    }
  };

  const handleStatusChange = async (quotationId, newStatus) => {
    try {
      await api.patch(`/quotations/${quotationId}/status`, { status: newStatus });
      setQuotations((prev) =>
        prev.map((q) => (q.id === quotationId ? { ...q, status: newStatus } : q))
      );
      showToast(`Status updated to ${newStatus.toUpperCase()}!`, 'success');
    } catch (err) {
      try {
        await api.put(`/quotations/${quotationId}`, { status: newStatus });
        setQuotations((prev) =>
          prev.map((q) => (q.id === quotationId ? { ...q, status: newStatus } : q))
        );
        showToast(`Status updated to ${newStatus.toUpperCase()}!`, 'success');
      } catch (e) {
        console.error(e);
        showToast('Failed to update status', 'error');
      }
    }
  };

  const normalizeStatus = (st) => {
    if (!st) return 'pending';
    const s = String(st).toLowerCase();
    if (s === 'approved' || s === 'converted' || s === 'accepted') return 'approved';
    if (s === 'rejected' || s === 'cancelled') return 'rejected';
    return 'pending';
  };

  const renderStatusSelect = (q) => {
    const currentStatus = normalizeStatus(q.status);
    const statusConfig = {
      pending: {
        label: 'Pending',
        bg: '#fffbeb',
        color: '#b45309',
        border: '#fde68a',
        icon: <HourglassEmpty sx={{ fontSize: 16, color: '#b45309' }} />
      },
      approved: {
        label: 'Approved',
        bg: '#f0fdf4',
        color: '#15803d',
        border: '#86efac',
        icon: <CheckCircle sx={{ fontSize: 16, color: '#15803d' }} />
      },
      rejected: {
        label: 'Rejected',
        bg: '#fef2f2',
        color: '#b91c1c',
        border: '#fca5a5',
        icon: <Cancel sx={{ fontSize: 16, color: '#b91c1c' }} />
      }
    };
    const cfg = statusConfig[currentStatus] || statusConfig.pending;

    return (
      <Select
        size="small"
        value={currentStatus}
        onChange={(e) => handleStatusChange(q.id, e.target.value)}
        sx={{
          height: 32,
          fontSize: '0.8rem',
          fontWeight: 700,
          borderRadius: 2,
          backgroundColor: cfg.bg,
          color: cfg.color,
          border: `1px solid ${cfg.border}`,
          '& .MuiSelect-select': {
            py: 0.5,
            px: 1.5,
            display: 'flex',
            alignItems: 'center',
            gap: 0.75
          },
          '& .MuiOutlinedInput-notchedOutline': { border: 'none' }
        }}
      >
        <MenuItem value="pending">
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <HourglassEmpty sx={{ fontSize: 16, color: '#b45309' }} />
            <Typography variant="body2" sx={{ fontWeight: 600, color: '#b45309' }}>Pending</Typography>
          </Box>
        </MenuItem>
        <MenuItem value="approved">
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <CheckCircle sx={{ fontSize: 16, color: '#15803d' }} />
            <Typography variant="body2" sx={{ fontWeight: 600, color: '#15803d' }}>Approved</Typography>
          </Box>
        </MenuItem>
        <MenuItem value="rejected">
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            <Cancel sx={{ fontSize: 16, color: '#b91c1c' }} />
            <Typography variant="body2" sx={{ fontWeight: 600, color: '#b91c1c' }}>Rejected</Typography>
          </Box>
        </MenuItem>
      </Select>
    );
  };

  const getCustomerDisplayName = (q) => {
    return q.customer_name || q.customer?.company_name || 'Valued Client';
  };

  const totals = calculateTotals();

  return (
    <Box sx={{ p: { xs: 1.5, sm: 3 }, maxWidth: 1200, mx: 'auto' }}>
      {/* Top Header matching Invoice_app style */}
      <Box sx={{ mb: 2.5 }}>
        <Typography
          variant={isMobile ? 'h6' : 'h5'}
          sx={{
            fontWeight: 800,
            fontFamily: '"Outfit", sans-serif',
            color: 'text.primary',
            letterSpacing: '-0.3px'
          }}
        >
          Quotations & Rate Estimates (1-Page Suite)
        </Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.3 }}>
          Fabric options (French Terry, Single Jersey, Fleece, Pique), creation form & table on 1 page
        </Typography>
      </Box>

      {/* Main Suite Card */}
      <Card elevation={2} sx={{ borderRadius: 3, overflow: 'hidden' }}>
        {/* Navigation Tabs */}
        <Box sx={{ borderBottom: 1, borderColor: 'divider', bgcolor: 'grey.50', px: { xs: 1, sm: 2 } }}>
          <Tabs
            value={activeTab}
            onChange={(e, val) => {
              setActiveTab(val);
              if (val === 0 && !editingId) {
                navigate('/quotations/create');
              } else if (val === 1) {
                navigate('/quotations/history');
              }
            }}
            textColor="primary"
            indicatorColor="primary"
            sx={{
              '& .MuiTab-root': {
                fontWeight: 700,
                fontSize: { xs: '0.85rem', sm: '0.95rem' },
                textTransform: 'none',
                minHeight: 52,
                gap: 1
              }
            }}
          >
            <Tab
              icon={<AddCircleOutline fontSize="small" />}
              iconPosition="start"
              label={editingId ? `Edit Quotation (${quotationNumber || 'QT'})` : 'Create Quotation Form'}
            />
            <Tab
              icon={<TableChart fontSize="small" />}
              iconPosition="start"
              label={`Quotation History Table (${quotations.length})`}
            />
          </Tabs>
        </Box>

        <CardContent sx={{ p: { xs: 2, sm: 3 } }}>
          {/* ============================================================ */}
          {/* TAB 0: CREATE / EDIT FORM                                     */}
          {/* ============================================================ */}
          {activeTab === 0 && (
            <Box>
              {formLoading ? (
                <Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}>
                  <CircularProgress />
                </Box>
              ) : (
                <form onSubmit={handleFormSubmit}>
                  {/* Top Bar for Form */}
                  <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2.5, flexWrap: 'wrap', gap: 1 }}>
                    <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
                      <Typography variant="subtitle1" sx={{ fontWeight: 800, color: 'primary.main' }}>
                        {editingId ? 'Edit Quotation Details' : 'New Quotation Estimate'}
                      </Typography>
                      <Chip
                        icon={
                          status === 'approved' ? <CheckCircle fontSize="small" /> :
                          status === 'rejected' ? <Cancel fontSize="small" /> :
                          <HourglassEmpty fontSize="small" />
                        }
                        label={status.toUpperCase()}
                        color={
                          status === 'approved' ? 'success' :
                          status === 'rejected' ? 'error' :
                          'warning'
                        }
                        size="small"
                        sx={{ fontWeight: 700 }}
                      />
                    </Box>

                    {editingId && (
                      <Button
                        size="small"
                        variant="outlined"
                        startIcon={<Add />}
                        onClick={resetForm}
                        sx={{ borderRadius: 2 }}
                      >
                        Start New Quote
                      </Button>
                    )}
                  </Box>

                  {/* 3-Column Quotation Meta Row */}
                  <Grid container spacing={2} sx={{ mb: 2 }}>
                    <Grid item xs={12} sm={4}>
                      <TextField
                        label="Quotation Number"
                        placeholder="Auto (QT-2026-0001)"
                        fullWidth
                        size="small"
                        value={quotationNumber}
                        onChange={(e) => setQuotationNumber(e.target.value)}
                      />
                    </Grid>

                    <Grid item xs={6} sm={4}>
                      <TextField
                        label="Quotation Date"
                        type="date"
                        fullWidth
                        size="small"
                        value={quotationDate}
                        onChange={(e) => setQuotationDate(e.target.value)}
                        InputLabelProps={{ shrink: true }}
                        required
                      />
                    </Grid>

                    <Grid item xs={6} sm={4}>
                      <TextField
                        label="Valid Until"
                        type="date"
                        fullWidth
                        size="small"
                        value={validUntil}
                        onChange={(e) => setValidUntil(e.target.value)}
                        InputLabelProps={{ shrink: true }}
                      />
                    </Grid>
                  </Grid>

                  {/* 3-Column Customer Row */}
                  <Box sx={{ mb: 2 }}>
                    <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
                      <Typography variant="caption" sx={{ fontWeight: 700, color: 'text.secondary', textTransform: 'uppercase' }}>
                        Customer / Client Information
                      </Typography>
                      {existingCustomers.length > 0 && (
                        <FormControlLabel
                          control={
                            <Switch
                              size="small"
                              checked={!useManualCustomer}
                              onChange={(e) => setUseManualCustomer(!e.target.checked)}
                            />
                          }
                          label={<Typography variant="caption" sx={{ fontWeight: 600 }}>Select Saved Client</Typography>}
                        />
                      )}
                    </Box>

                    <Grid container spacing={2}>
                      {!useManualCustomer ? (
                        <Grid item xs={12} sm={4}>
                          <TextField
                            select
                            label="Select Saved Customer *"
                            fullWidth
                            size="small"
                            required
                            value={selectedCustomerId}
                            onChange={(e) => handleCustomerSelect(e.target.value)}
                          >
                            {existingCustomers.map((cust) => (
                              <MenuItem key={cust.id} value={cust.id}>
                                {cust.company_name} {cust.city ? `(${cust.city})` : ''}
                              </MenuItem>
                            ))}
                          </TextField>
                        </Grid>
                      ) : (
                        <Grid item xs={12} sm={4}>
                          <TextField
                            label="Customer Company Name *"
                            required
                            fullWidth
                            size="small"
                            value={customerName}
                            onChange={(e) => setCustomerName(e.target.value)}
                            placeholder="e.g. Paramount Textiles Ltd"
                          />
                        </Grid>
                      )}

                      <Grid item xs={12} sm={4}>
                        <TextField
                          label="Customer GSTIN (Optional)"
                          fullWidth
                          size="small"
                          value={customerGst}
                          onChange={(e) => setCustomerGst(e.target.value)}
                          placeholder="e.g. 33AAAAA0000A1Z5"
                        />
                      </Grid>

                      <Grid item xs={12} sm={4}>
                        <TextField
                          label="Payment Terms"
                          fullWidth
                          size="small"
                          value={paymentTerms}
                          onChange={(e) => setPaymentTerms(e.target.value)}
                          placeholder="Payment within 30 days..."
                        />
                      </Grid>

                      <Grid item xs={12}>
                        <TextField
                          label="Customer Address & Location (Optional)"
                          multiline
                          rows={1.5}
                          fullWidth
                          size="small"
                          value={customerAddress}
                          onChange={(e) => setCustomerAddress(e.target.value)}
                          placeholder="Street, City, State, Pincode"
                        />
                      </Grid>
                    </Grid>
                  </Box>

                  {/* Line Items Section matching Invoice_app Fabric & Spec Grid */}
                  <Box sx={{ mb: 2.5 }}>
                    <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1.5, flexWrap: 'wrap', gap: 1 }}>
                      <Typography variant="subtitle2" sx={{ fontWeight: 800, color: 'text.primary', display: 'flex', alignItems: 'center', gap: 0.75 }}>
                        <LocalOffer fontSize="small" sx={{ color: 'primary.main' }} />
                        Quotation Line Items (Fabric Selection & Specs)
                      </Typography>

                      <Button
                        startIcon={<Add />}
                        variant="outlined"
                        size="small"
                        onClick={addItemRow}
                        sx={{ borderRadius: 2 }}
                      >
                        Add Item
                      </Button>
                    </Box>

                    <Stack spacing={1.5}>
                      {items.map((item, index) => (
                        <Paper
                          key={index}
                          elevation={0}
                          sx={{
                            p: 2,
                            borderRadius: 2.5,
                            border: '1px solid #e2e8f0',
                            bgcolor: '#f8fafc'
                          }}
                        >
                          <Grid container spacing={1.5} alignItems="center">
                            {/* Fabric Type */}
                            <Grid item xs={12} sm={3.5}>
                              <TextField
                                select
                                label="Fabric Type Options"
                                size="small"
                                fullWidth
                                value={item.fabric_type}
                                onChange={(e) => handleItemChange(index, 'fabric_type', e.target.value)}
                              >
                                {FABRIC_OPTIONS.map((f) => (
                                  <MenuItem key={f} value={f}>
                                    {f}
                                  </MenuItem>
                                ))}
                              </TextField>
                              {item.fabric_type === 'Custom Fabric' && (
                                <TextField
                                  label="Custom Fabric Specification"
                                  size="small"
                                  fullWidth
                                  sx={{ mt: 1 }}
                                  value={item.custom_fabric}
                                  onChange={(e) => handleItemChange(index, 'custom_fabric', e.target.value)}
                                  placeholder="Specify custom fabric name"
                                  required
                                />
                              )}
                            </Grid>

                            {/* Quantity */}
                            <Grid item xs={6} sm={1.5}>
                              <TextField
                                label="Quantity"
                                type="number"
                                size="small"
                                fullWidth
                                value={item.quantity}
                                onChange={(e) => handleItemChange(index, 'quantity', e.target.value)}
                                inputProps={{ min: 0.01, step: 1 }}
                              />
                            </Grid>

                            {/* Rate */}
                            <Grid item xs={6} sm={1.5}>
                              <TextField
                                label="Rate (₹/kg)"
                                type="number"
                                size="small"
                                fullWidth
                                value={item.rate}
                                onChange={(e) => handleItemChange(index, 'rate', e.target.value)}
                                inputProps={{ min: 0, step: 0.5 }}
                              />
                            </Grid>

                            {/* Dia */}
                            <Grid item xs={6} sm={1.5}>
                              <TextField
                                label="Dia"
                                size="small"
                                fullWidth
                                value={item.dia}
                                onChange={(e) => handleItemChange(index, 'dia', e.target.value)}
                                placeholder='30"'
                              />
                            </Grid>

                            {/* Gauge */}
                            <Grid item xs={6} sm={1.5}>
                              <TextField
                                label="Gauge"
                                size="small"
                                fullWidth
                                value={item.gauge}
                                onChange={(e) => handleItemChange(index, 'gauge', e.target.value)}
                                placeholder="24 GG"
                              />
                            </Grid>

                            {/* Unit */}
                            <Grid item xs={9} sm={1.5}>
                              <TextField
                                select
                                label="Unit"
                                size="small"
                                fullWidth
                                value={item.unit}
                                onChange={(e) => handleItemChange(index, 'unit', e.target.value)}
                              >
                                {UNIT_OPTIONS.map((u) => (
                                  <MenuItem key={u} value={u}>
                                    {u}
                                  </MenuItem>
                                ))}
                              </TextField>
                            </Grid>

                            {/* Delete Button */}
                            <Grid item xs={3} sm={1} sx={{ textAlign: 'center' }}>
                              <IconButton
                                color="error"
                                size="small"
                                onClick={() => removeItemRow(index)}
                                disabled={items.length === 1}
                              >
                                <Delete fontSize="small" />
                              </IconButton>
                            </Grid>

                            {/* Line Subtotal */}
                            <Grid item xs={12}>
                              <Box sx={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', pt: 0.5 }}>
                                <Typography variant="caption" color="text.secondary" sx={{ mr: 1 }}>
                                  Line Amount:
                                </Typography>
                                <Typography variant="body2" sx={{ fontWeight: 800, color: 'primary.main' }}>
                                  ₹ {item.amount.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                                </Typography>
                              </Box>
                            </Grid>
                          </Grid>
                        </Paper>
                      ))}
                    </Stack>
                  </Box>

                  {/* Status, Remarks & Estimated Total */}
                  <Grid container spacing={2} sx={{ mb: 3 }}>
                    <Grid item xs={12} sm={4}>
                      <TextField
                        select
                        label="Quotation Status"
                        fullWidth
                        size="small"
                        value={status}
                        onChange={(e) => setStatus(e.target.value)}
                      >
                        <MenuItem value="pending">⏳ Pending</MenuItem>
                        <MenuItem value="approved">✓ Approved</MenuItem>
                        <MenuItem value="rejected">✕ Rejected</MenuItem>
                      </TextField>
                    </Grid>

                    <Grid item xs={12} sm={8}>
                      <TextField
                        label="Job Work Description / Remarks"
                        fullWidth
                        size="small"
                        value={jobWorkDescription}
                        onChange={(e) => setJobWorkDescription(e.target.value)}
                        placeholder="Knitting Job Work Rate Quotation"
                      />
                    </Grid>
                  </Grid>

                  {/* Bottom Action Card */}
                  <Card elevation={0} sx={{ p: 2, borderRadius: 2.5, bgcolor: 'primary.50', border: '1px solid #bfdbfe' }}>
                    <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 2 }}>
                      <Box>
                        <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 700, textTransform: 'uppercase' }}>
                          Estimated Grand Total
                        </Typography>
                        <Typography variant="h5" sx={{ fontWeight: 800, color: 'primary.main' }}>
                          ₹ {totals.grandTotal}
                        </Typography>
                      </Box>

                      <Button
                        type="submit"
                        variant="contained"
                        size="large"
                        startIcon={submitting ? <CircularProgress size={20} color="inherit" /> : <Save />}
                        disabled={submitting}
                        sx={{
                          py: 1.3,
                          px: 3.5,
                          borderRadius: 2.5,
                          fontWeight: 700,
                          fontSize: '1rem',
                          textTransform: 'none',
                          boxShadow: '0 4px 14px rgba(37, 99, 235, 0.3)'
                        }}
                      >
                        {editingId ? 'Update Quotation Estimate' : 'Save Quotation Estimate'}
                      </Button>
                    </Box>
                  </Card>
                </form>
              )}
            </Box>
          )}

          {/* ============================================================ */}
          {/* TAB 1: QUOTATION HISTORY TABLE                                */}
          {/* ============================================================ */}
          {activeTab === 1 && (
            <Box>
              {/* Filter & Search Bar */}
              <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center', mb: 2.5 }}>
                <TextField
                  size="small"
                  placeholder="Search quotation #, customer..."
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  sx={{ flexGrow: 1, minWidth: 220 }}
                  InputProps={{
                    startAdornment: (
                      <InputAdornment position="start">
                        <Search fontSize="small" />
                      </InputAdornment>
                    )
                  }}
                />

                <Select
                  size="small"
                  displayEmpty
                  value={statusFilter}
                  onChange={(e) => setStatusFilter(e.target.value)}
                  sx={{ minWidth: 140 }}
                >
                  <MenuItem value="">All Statuses</MenuItem>
                  <MenuItem value="pending">Pending</MenuItem>
                  <MenuItem value="approved">Approved</MenuItem>
                  <MenuItem value="rejected">Rejected</MenuItem>
                </Select>

                <Button
                  variant="contained"
                  startIcon={<Add />}
                  size="small"
                  onClick={() => {
                    resetForm();
                    setActiveTab(0);
                  }}
                  sx={{ borderRadius: 2, fontWeight: 700 }}
                >
                  New Quote
                </Button>
              </Box>

              {historyLoading ? (
                <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}>
                  <CircularProgress />
                </Box>
              ) : quotations.length === 0 ? (
                <Card elevation={0} sx={{ borderRadius: 3, textAlign: 'center', py: 6, border: '1px dashed #cbd5e1' }}>
                  <Typography variant="body1" color="text.secondary">
                    No quotations found.
                  </Typography>
                  <Button
                    variant="text"
                    startIcon={<Add />}
                    onClick={() => {
                      resetForm();
                      setActiveTab(0);
                    }}
                    sx={{ mt: 1 }}
                  >
                    Create new quotation estimate
                  </Button>
                </Card>
              ) : isMobile ? (
                /* Mobile Cards */
                <Stack spacing={1.5}>
                  {quotations.map((q) => (
                    <Card key={q.id} elevation={1} sx={{ borderRadius: 2.5, borderLeft: '4px solid #2563eb' }}>
                      <CardContent sx={{ p: 2, '&:last-child': { pb: 2 } }}>
                        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', mb: 1, gap: 1 }}>
                          <Box>
                            <Typography variant="subtitle1" sx={{ fontWeight: 800, color: 'primary.main', lineHeight: 1.2 }}>
                              {q.quotation_number}
                            </Typography>
                            <Typography variant="body2" sx={{ fontWeight: 700, mt: 0.5 }}>
                              {getCustomerDisplayName(q)}
                            </Typography>
                          </Box>
                          <Box sx={{ flexShrink: 0 }}>
                            {renderStatusSelect(q)}
                          </Box>
                        </Box>

                        <Typography variant="caption" color="text.secondary" display="block" sx={{ mb: 1 }}>
                          Date: {new Date(q.quotation_date).toLocaleDateString('en-IN')}
                          {q.valid_until ? ` • Valid: ${new Date(q.valid_until).toLocaleDateString('en-IN')}` : ''}
                        </Typography>

                        <Divider sx={{ my: 1 }} />

                        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                          <Box>
                            <Typography variant="caption" color="text.secondary">Total Amount</Typography>
                            <Typography variant="h6" sx={{ fontWeight: 800, color: 'text.primary' }}>
                              ₹ {q.grand_total ? q.grand_total.toLocaleString('en-IN', { minimumFractionDigits: 2 }) : '0.00'}
                            </Typography>
                          </Box>

                          <Box sx={{ display: 'flex', gap: 0.5 }}>
                            <IconButton
                              color="primary"
                              size="small"
                              onClick={() => handleDownloadPdf(q)}
                              disabled={downloadingId === q.id}
                              sx={{ bgcolor: 'primary.50' }}
                            >
                              {downloadingId === q.id ? <CircularProgress size={18} /> : <Download fontSize="small" />}
                            </IconButton>

                            <IconButton
                              color="info"
                              size="small"
                              onClick={() => {
                                setEditingId(q.id);
                                loadQuotationForEdit(q.id);
                                setActiveTab(0);
                              }}
                              sx={{ bgcolor: 'grey.100' }}
                            >
                              <Edit fontSize="small" />
                            </IconButton>

                            <IconButton color="error" size="small" onClick={() => handleDelete(q.id)} sx={{ bgcolor: 'error.50' }}>
                              <Delete fontSize="small" />
                            </IconButton>
                          </Box>
                        </Box>
                      </CardContent>
                    </Card>
                  ))}
                </Stack>
              ) : (
                /* Desktop Table matching Invoice_app */
                <TableContainer component={Paper} elevation={0} sx={{ borderRadius: 2.5, border: '1px solid #e2e8f0' }}>
                  <Table sx={{ minWidth: 700 }}>
                    <TableHead sx={{ bgcolor: 'grey.100' }}>
                      <TableRow>
                        <TableCell sx={{ fontWeight: 700 }}>Quotation #</TableCell>
                        <TableCell sx={{ fontWeight: 700 }}>Customer Name</TableCell>
                        <TableCell sx={{ fontWeight: 700 }}>Date</TableCell>
                        <TableCell sx={{ fontWeight: 700 }}>Fabric / Item</TableCell>
                        <TableCell align="right" sx={{ fontWeight: 700 }}>Total (₹)</TableCell>
                        <TableCell align="center" sx={{ fontWeight: 700 }}>Status</TableCell>
                        <TableCell align="center" sx={{ fontWeight: 700 }}>Actions</TableCell>
                      </TableRow>
                    </TableHead>

                    <TableBody>
                      {quotations.map((q) => {
                        const firstItemName = q.items && q.items.length > 0 ? (q.items[0].product_name || 'Fabric Item') : 'General Fabric';
                        const firstItemQty = q.items && q.items.length > 0 ? q.items[0].quantity : null;
                        const firstItemRate = q.items && q.items.length > 0 ? q.items[0].rate : null;
                        const fabricDetail = firstItemQty && firstItemRate ? `${firstItemName} (${firstItemQty} kg @ ₹${firstItemRate})` : firstItemName;

                        return (
                          <TableRow key={q.id} hover>
                            <TableCell sx={{ fontWeight: 700, color: 'primary.main' }}>
                              {q.quotation_number}
                            </TableCell>
                            <TableCell sx={{ fontWeight: 600 }}>
                              {getCustomerDisplayName(q)}
                            </TableCell>
                            <TableCell>{new Date(q.quotation_date).toLocaleDateString('en-IN')}</TableCell>
                            <TableCell sx={{ color: 'text.secondary', fontSize: '0.85rem' }}>
                              {fabricDetail}
                            </TableCell>
                            <TableCell align="right" sx={{ fontWeight: 700 }}>
                              ₹ {q.grand_total ? q.grand_total.toLocaleString('en-IN', { minimumFractionDigits: 2 }) : '0.00'}
                            </TableCell>
                            <TableCell align="center">
                              {renderStatusSelect(q)}
                            </TableCell>
                            <TableCell align="center">
                              <Box sx={{ display: 'flex', justifyContent: 'center', gap: 0.5 }}>
                                <Tooltip title="Download PDF">
                                  <IconButton
                                    color="primary"
                                    size="small"
                                    onClick={() => handleDownloadPdf(q)}
                                    disabled={downloadingId === q.id}
                                  >
                                    {downloadingId === q.id ? <CircularProgress size={18} /> : <Download fontSize="small" />}
                                  </IconButton>
                                </Tooltip>

                                <Tooltip title="Edit Quotation">
                                  <IconButton
                                    color="info"
                                    size="small"
                                    onClick={() => {
                                      setEditingId(q.id);
                                      loadQuotationForEdit(q.id);
                                      setActiveTab(0);
                                    }}
                                  >
                                    <Edit fontSize="small" />
                                  </IconButton>
                                </Tooltip>

                                <Tooltip title="Delete Quotation">
                                  <IconButton color="error" size="small" onClick={() => handleDelete(q.id)}>
                                    <Delete fontSize="small" />
                                  </IconButton>
                                </Tooltip>
                              </Box>
                            </TableCell>
                          </TableRow>
                        );
                      })}
                    </TableBody>
                  </Table>
                </TableContainer>
              )}
            </Box>
          )}
        </CardContent>
      </Card>

      {/* Toast Notification */}
      <Snackbar
        open={toast.open}
        autoHideDuration={4000}
        onClose={() => setToast({ ...toast, open: false })}
      >
        <Alert severity={toast.severity} sx={{ width: '100%' }}>
          {toast.message}
        </Alert>
      </Snackbar>
    </Box>
  );
};

export default Quotations;
