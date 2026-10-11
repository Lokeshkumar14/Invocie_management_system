import React, { useState, useEffect } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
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
  useTheme,
  useMediaQuery,
  FormControlLabel,
  Switch
} from '@mui/material';
import { Add, Delete, Save, ArrowBack, Description, Business, LocalOffer, CheckCircle, Cancel, HourglassEmpty } from '@mui/icons-material';
import api from '../services/api';

const FABRIC_OPTIONS = [
  '2 Thread French Terry',
  'Single Jersey',
  '3 Thread Fleece',
  'Single Tuck Pique',
  'Interlock',
  'Custom Fabric'
];

const QuotationCreate = () => {
  const { id } = useParams();
  const isEditMode = Boolean(id);
  const navigate = useNavigate();
  const theme = useTheme();
  const isMobile = useMediaQuery(theme.breakpoints.down('sm'));

  const [existingCustomers, setExistingCustomers] = useState([]);
  const [loading, setLoading] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [useManualCustomer, setUseManualCustomer] = useState(true);

  // Form State
  const [quotationNumber, setQuotationNumber] = useState('');
  const [quotationDate, setQuotationDate] = useState(new Date().toISOString().split('T')[0]);
  const [validUntil, setValidUntil] = useState('');
  
  // Customer Details (Manual or Picked)
  const [selectedCustomerId, setSelectedCustomerId] = useState('');
  const [customerName, setCustomerName] = useState('');
  const [customerAddress, setCustomerAddress] = useState('');
  const [customerGst, setCustomerGst] = useState('');

  const [paymentTerms, setPaymentTerms] = useState('Payment within 30 days from quotation date');
  const [jobWorkDescription, setJobWorkDescription] = useState('Knitting Job Work Rate Quotation');
  const [remarks, setRemarks] = useState('');
  const [status, setStatus] = useState('pending');

  // Items State
  const [items, setItems] = useState([
    {
      fabric_type: '2 Thread French Terry',
      custom_fabric: '',
      quantity: 1,
      rate: 100,
      dia: '30',
      gauge: '24',
      unit: 'kg',
      amount: 100
    }
  ]);

  // Toast
  const [toast, setToast] = useState({ open: false, message: '', severity: 'success' });

  useEffect(() => {
    fetchCustomers();
    if (isEditMode) {
      fetchQuotationDetails();
    }
  }, [id]);

  const fetchCustomers = async () => {
    try {
      const res = await api.get('/customers');
      setExistingCustomers(res.data);
    } catch (err) {
      console.error(err);
    }
  };

  const fetchQuotationDetails = async () => {
    setLoading(true);
    try {
      const res = await api.get(`/quotations/${id}`);
      const data = res.data;
      setQuotationNumber(data.quotation_number);
      setQuotationDate(data.quotation_date);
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
          data.items.map((item) => {
            const pName = item.product_name || item.product?.product_name || '2 Thread French Terry';
            const isStandard = FABRIC_OPTIONS.includes(pName);
            return {
              fabric_type: isStandard ? pName : 'Custom Fabric',
              custom_fabric: isStandard ? '' : pName,
              quantity: item.quantity,
              rate: item.rate,
              dia: item.dia || '30',
              gauge: item.gauge || '24',
              unit: item.product?.unit || 'kg',
              amount: item.amount
            };
          })
        );
      }
    } catch (err) {
      showToast('Failed to load quotation details', 'error');
    } finally {
      setLoading(false);
    }
  };

  const showToast = (message, severity = 'success') => {
    setToast({ open: true, message, severity });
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
        quantity: 1,
        rate: 100,
        dia: '30',
        gauge: '24',
        unit: 'kg',
        amount: 100
      }
    ]);
  };

  const removeItemRow = (index) => {
    if (items.length === 1) {
      showToast('At least one item is required', 'warning');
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

  const handleSubmit = async (e) => {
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
        dia: String(it.dia || '30'),
        gauge: String(it.gauge || '24')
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
      if (isEditMode) {
        await api.put(`/quotations/${id}`, payload);
        showToast('Quotation updated successfully!');
      } else {
        await api.post('/quotations', payload);
        showToast('Quotation created successfully!');
      }
      setTimeout(() => navigate('/quotations/history'), 1200);
    } catch (err) {
      console.error(err);
      const msg = err.response?.data?.detail || 'Failed to save quotation';
      showToast(msg, 'error');
    } finally {
      setSubmitting(false);
    }
  };

  const totals = calculateTotals();

  if (loading) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}>
        <CircularProgress />
      </Box>
    );
  }

  return (
    <Box sx={{ maxWidth: 1000, mx: 'auto', pb: 8, p: { xs: 1, sm: 2 } }}>
      {/* Mobile-Friendly Top Bar */}
      <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
          <IconButton onClick={() => navigate('/quotations/history')} edge="start">
            <ArrowBack />
          </IconButton>
          <Typography variant={isMobile ? 'h6' : 'h5'} sx={{ fontWeight: 700, fontFamily: '"Outfit", sans-serif' }}>
            {isEditMode ? 'Edit Quotation' : 'Create Quotation'}
          </Typography>
        </Box>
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

      <form onSubmit={handleSubmit}>
        <Grid container spacing={2}>
          {/* Customer Details Card (Manual First) */}
          <Grid item xs={12}>
            <Card elevation={2} sx={{ borderRadius: 3 }}>
              <CardContent sx={{ p: { xs: 2, sm: 3 } }}>
                <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2, flexWrap: 'wrap', gap: 1 }}>
                  <Typography variant="subtitle1" sx={{ fontWeight: 700, display: 'flex', alignItems: 'center', gap: 1, color: 'primary.main' }}>
                    <Business fontSize="small" /> Customer Company Details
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

                {!useManualCustomer ? (
                  <Grid container spacing={2}>
                    <Grid item xs={12}>
                      <TextField
                        select
                        label="Select Saved Customer"
                        fullWidth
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
                  </Grid>
                ) : (
                  <Grid container spacing={2}>
                    <Grid item xs={12} sm={6}>
                      <TextField
                        label="Customer / Company Name"
                        required
                        fullWidth
                        value={customerName}
                        onChange={(e) => setCustomerName(e.target.value)}
                        placeholder="e.g. Paramount Textiles Ltd"
                      />
                    </Grid>

                    <Grid item xs={12} sm={6}>
                      <TextField
                        label="GSTIN Number (Optional)"
                        fullWidth
                        value={customerGst}
                        onChange={(e) => setCustomerGst(e.target.value)}
                        placeholder="e.g. 33AAAAA0000A1Z5"
                      />
                    </Grid>

                    <Grid item xs={12}>
                      <TextField
                        label="Customer Address & Location"
                        multiline
                        rows={2}
                        fullWidth
                        value={customerAddress}
                        onChange={(e) => setCustomerAddress(e.target.value)}
                        placeholder="Street, City, State, Pincode"
                      />
                    </Grid>
                  </Grid>
                )}
              </CardContent>
            </Card>
          </Grid>

          {/* Quotation Meta */}
          <Grid item xs={12}>
            <Card elevation={2} sx={{ borderRadius: 3 }}>
              <CardContent sx={{ p: { xs: 2, sm: 3 } }}>
                <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 2, color: 'primary.main' }}>
                  Quotation Meta & Subject
                </Typography>
                <Grid container spacing={2}>
                  <Grid item xs={12} sm={3}>
                    <TextField
                      label="Quotation Number"
                      placeholder="Auto (QT-2026-0001)"
                      fullWidth
                      value={quotationNumber}
                      onChange={(e) => setQuotationNumber(e.target.value)}
                    />
                  </Grid>

                  <Grid item xs={6} sm={3}>
                    <TextField
                      label="Date of Issue"
                      type="date"
                      fullWidth
                      value={quotationDate}
                      onChange={(e) => setQuotationDate(e.target.value)}
                      InputLabelProps={{ shrink: true }}
                      required
                    />
                  </Grid>

                  <Grid item xs={6} sm={3}>
                    <TextField
                      label="Valid Until"
                      type="date"
                      fullWidth
                      value={validUntil}
                      onChange={(e) => setValidUntil(e.target.value)}
                      InputLabelProps={{ shrink: true }}
                    />
                  </Grid>

                  <Grid item xs={12} sm={3}>
                    <TextField
                      select
                      label="Status"
                      fullWidth
                      value={status}
                      onChange={(e) => setStatus(e.target.value)}
                    >
                      <MenuItem value="pending">Pending</MenuItem>
                      <MenuItem value="approved">Approved</MenuItem>
                      <MenuItem value="rejected">Rejected</MenuItem>
                    </TextField>
                  </Grid>

                  <Grid item xs={12}>
                    <TextField
                      label="Quotation Subject / Description"
                      fullWidth
                      value={jobWorkDescription}
                      onChange={(e) => setJobWorkDescription(e.target.value)}
                    />
                  </Grid>
                </Grid>
              </CardContent>
            </Card>
          </Grid>

          {/* Commercial Details & Fabric Items (Mobile Stacked Cards) */}
          <Grid item xs={12}>
            <Card elevation={2} sx={{ borderRadius: 3 }}>
              <CardContent sx={{ p: { xs: 2, sm: 3 } }}>
                <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2, flexWrap: 'wrap', gap: 1 }}>
                  <Typography variant="subtitle1" sx={{ fontWeight: 700, display: 'flex', alignItems: 'center', gap: 1, color: 'primary.main' }}>
                    <LocalOffer fontSize="small" /> Commercial Rates & Fabric Items
                  </Typography>

                  <Button
                    startIcon={<Add />}
                    variant="contained"
                    size="small"
                    onClick={addItemRow}
                    sx={{ borderRadius: 2 }}
                  >
                    Add Fabric
                  </Button>
                </Box>

                {/* Mobile Friendly Card List */}
                <Box sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
                  {items.map((item, index) => (
                    <Paper
                      key={index}
                      variant="outlined"
                      sx={{
                        p: { xs: 1.5, sm: 2 },
                        borderRadius: 2,
                        bgcolor: 'grey.50',
                        position: 'relative'
                      }}
                    >
                      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1.5 }}>
                        <Chip
                          label={`Item #${index + 1}`}
                          size="small"
                          color="primary"
                          variant="outlined"
                          sx={{ fontWeight: 700 }}
                        />
                        {items.length > 1 && (
                          <IconButton
                            color="error"
                            size="small"
                            onClick={() => removeItemRow(index)}
                          >
                            <Delete fontSize="small" />
                          </IconButton>
                        )}
                      </Box>

                      <Grid container spacing={1.5}>
                        {/* Fabric Selection */}
                        <Grid item xs={12} sm={6}>
                          <TextField
                            select
                            label="Fabric Quality"
                            fullWidth
                            size="small"
                            value={item.fabric_type}
                            onChange={(e) => handleItemChange(index, 'fabric_type', e.target.value)}
                          >
                            {FABRIC_OPTIONS.map((fab) => (
                              <MenuItem key={fab} value={fab}>
                                {fab}
                              </MenuItem>
                            ))}
                          </TextField>
                        </Grid>

                        {/* Custom Fabric Name if selected */}
                        {item.fabric_type === 'Custom Fabric' && (
                          <Grid item xs={12} sm={6}>
                            <TextField
                              label="Custom Fabric Name"
                              fullWidth
                              size="small"
                              value={item.custom_fabric}
                              onChange={(e) => handleItemChange(index, 'custom_fabric', e.target.value)}
                              placeholder="Enter fabric specification"
                            />
                          </Grid>
                        )}

                        {/* Dia */}
                        <Grid item xs={6} sm={3}>
                          <TextField
                            label="Dia"
                            size="small"
                            fullWidth
                            value={item.dia}
                            onChange={(e) => handleItemChange(index, 'dia', e.target.value)}
                            placeholder="30"
                          />
                        </Grid>

                        {/* Gauge */}
                        <Grid item xs={6} sm={3}>
                          <TextField
                            label="Gauge"
                            size="small"
                            fullWidth
                            value={item.gauge}
                            onChange={(e) => handleItemChange(index, 'gauge', e.target.value)}
                            placeholder="24"
                          />
                        </Grid>

                        {/* Quantity */}
                        <Grid item xs={6} sm={3}>
                          <TextField
                            label="Qty (kg)"
                            type="number"
                            size="small"
                            fullWidth
                            value={item.quantity}
                            onChange={(e) => handleItemChange(index, 'quantity', e.target.value)}
                            inputProps={{ min: 0.01, step: 0.01 }}
                          />
                        </Grid>

                        {/* Rate */}
                        <Grid item xs={6} sm={3}>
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

                        {/* Amount */}
                        <Grid item xs={12}>
                          <Box sx={{ display: 'flex', justifyContent: 'flex-end', alignItems: 'center', pt: 1, borderTop: '1px dashed #cbd5e1' }}>
                            <Typography variant="body2" sx={{ mr: 1, color: 'text.secondary' }}>
                              Item Amount:
                            </Typography>
                            <Typography variant="subtitle1" sx={{ fontWeight: 800, color: 'primary.main' }}>
                              ₹ {item.amount.toFixed(2)}
                            </Typography>
                          </Box>
                        </Grid>
                      </Grid>
                    </Paper>
                  ))}
                </Box>
              </CardContent>
            </Card>
          </Grid>

          {/* Terms & Total Summary */}
          <Grid item xs={12} sm={7}>
            <Card elevation={2} sx={{ borderRadius: 3 }}>
              <CardContent sx={{ p: { xs: 2, sm: 3 } }}>
                <Typography variant="subtitle1" sx={{ fontWeight: 700, mb: 1.5, color: 'primary.main' }}>
                  Terms & Conditions
                </Typography>
                <TextField
                  multiline
                  rows={3}
                  fullWidth
                  value={paymentTerms}
                  onChange={(e) => setPaymentTerms(e.target.value)}
                  placeholder="Standard terms and conditions..."
                />
              </CardContent>
            </Card>
          </Grid>

          <Grid item xs={12} sm={5}>
            <Card elevation={3} sx={{ borderRadius: 3, bgcolor: 'primary.50', border: '1px solid #93c5fd' }}>
              <CardContent sx={{ p: { xs: 2, sm: 3 } }}>
                <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
                  <Typography variant="h6" sx={{ fontWeight: 700 }}>
                    Estimated Total:
                  </Typography>
                  <Typography variant="h4" sx={{ fontWeight: 800, color: 'primary.main' }}>
                    ₹ {totals.grandTotal}
                  </Typography>
                </Box>

                <Button
                  type="submit"
                  variant="contained"
                  size="large"
                  fullWidth
                  startIcon={submitting ? <CircularProgress size={20} color="inherit" /> : <Save />}
                  disabled={submitting}
                  sx={{ py: 1.8, borderRadius: 2.5, fontWeight: 700, fontSize: '1.05rem', textTransform: 'none' }}
                >
                  {isEditMode ? 'Update Quotation' : 'Save & Generate PDF'}
                </Button>
              </CardContent>
            </Card>
          </Grid>
        </Grid>
      </form>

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

export default QuotationCreate;
