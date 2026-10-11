import React, { useState, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Box,
  Typography,
  Card,
  CardContent,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Paper,
  IconButton,
  CircularProgress,
  Snackbar,
  Alert,
  Tooltip,
  MenuItem,
  Select,
  Button,
  TextField,
  InputAdornment,
  useTheme,
  useMediaQuery,
  Stack,
  Divider
} from '@mui/material';
import {
  Download,
  Delete,
  Edit,
  Add,
  Search,
  CheckCircle,
  Cancel,
  HourglassEmpty
} from '@mui/icons-material';
import api from '../services/api';

const QuotationHistory = () => {
  const [quotations, setQuotations] = useState([]);
  const [loading, setLoading] = useState(true);
  const [downloadingId, setDownloadingId] = useState(null);
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');

  const theme = useTheme();
  const isMobile = useMediaQuery(theme.breakpoints.down('sm'));

  // Toast
  const [toast, setToast] = useState({ open: false, message: '', severity: 'success' });

  const navigate = useNavigate();

  const fetchQuotations = async () => {
    setLoading(true);
    try {
      let url = '/quotations?';
      if (statusFilter) url += `status=${statusFilter}&`;
      if (search) url += `search=${encodeURIComponent(search)}&`;

      const response = await api.get(url);
      setQuotations(response.data);
    } catch (err) {
      console.error(err);
      showToast('Failed to fetch quotation history', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchQuotations();
  }, [statusFilter, search]);

  const showToast = (message, severity = 'success') => {
    setToast({ open: true, message, severity });
  };

  const handleDownloadPdf = async (quotation) => {
    setDownloadingId(quotation.id);
    try {
      const response = await api.get(`/quotations/${quotation.id}/pdf`, {
        responseType: 'blob'
      });
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/pdf' }));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', `Quotation_${quotation.quotation_number}.pdf`);
      document.body.appendChild(link);
      link.click();
      link.remove();
      showToast('PDF downloaded successfully');
    } catch (err) {
      console.error(err);
      showToast('Failed to download PDF', 'error');
    } finally {
      setDownloadingId(null);
    }
  };

  const handleDelete = async (id) => {
    if (!window.confirm('Are you sure you want to delete this quotation?')) return;
    try {
      await api.delete(`/quotations/${id}`);
      setQuotations(quotations.filter((q) => q.id !== id));
      showToast('Quotation deleted successfully');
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
      showToast(`Quotation status updated to ${newStatus.charAt(0).toUpperCase() + newStatus.slice(1)}!`, 'success');
    } catch (err) {
      console.error(err);
      try {
        await api.put(`/quotations/${quotationId}`, { status: newStatus });
        setQuotations((prev) =>
          prev.map((q) => (q.id === quotationId ? { ...q, status: newStatus } : q))
        );
        showToast(`Quotation status updated to ${newStatus.charAt(0).toUpperCase() + newStatus.slice(1)}!`, 'success');
      } catch (e) {
        showToast('Failed to update status', 'error');
      }
    }
  };

  const normalizeStatus = (status) => {
    if (!status) return 'pending';
    const s = String(status).toLowerCase();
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
        border: '#fde68a'
      },
      approved: {
        label: 'Approved',
        bg: '#f0fdf4',
        color: '#15803d',
        border: '#86efac'
      },
      rejected: {
        label: 'Rejected',
        bg: '#fef2f2',
        color: '#b91c1c',
        border: '#fca5a5'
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

  return (
    <Box sx={{ p: { xs: 1, sm: 2 } }}>
      {/* Header */}
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
        <Typography variant={isMobile ? 'h6' : 'h5'} sx={{ fontWeight: 700, fontFamily: '"Outfit", sans-serif' }}>
          Quotations
        </Typography>

        <Button
          variant="contained"
          startIcon={<Add />}
          size={isMobile ? 'small' : 'medium'}
          onClick={() => navigate('/quotations/create')}
          sx={{ borderRadius: 2, fontWeight: 600 }}
        >
          New Quote
        </Button>
      </Box>

      {/* Filters Card */}
      <Card elevation={1} sx={{ mb: 2, borderRadius: 2 }}>
        <CardContent sx={{ p: 1.5, '&:last-child': { pb: 1.5 } }}>
          <Box sx={{ display: 'flex', gap: 1.5, flexWrap: 'wrap', alignItems: 'center' }}>
            <TextField
              size="small"
              placeholder="Search quotation..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              sx={{ flexGrow: 1, minWidth: 200 }}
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
          </Box>
        </CardContent>
      </Card>

      {/* Quotations List: Mobile Stacked Cards vs Desktop Table */}
      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 6 }}>
          <CircularProgress />
        </Box>
      ) : quotations.length === 0 ? (
        <Card elevation={1} sx={{ borderRadius: 3, textAlign: 'center', py: 5 }}>
          <Typography variant="body1" color="text.secondary">
            No quotations found.
          </Typography>
          <Button
            variant="text"
            startIcon={<Add />}
            onClick={() => navigate('/quotations/create')}
            sx={{ mt: 1 }}
          >
            Create new quotation
          </Button>
        </Card>
      ) : isMobile ? (
        /* Mobile Card List */
        <Stack spacing={1.5}>
          {quotations.map((q) => (
            <Card key={q.id} elevation={2} sx={{ borderRadius: 3, borderLeft: '4px solid #2563eb' }}>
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
                    {/* PDF */}
                    <IconButton
                      color="primary"
                      size="small"
                      onClick={() => handleDownloadPdf(q)}
                      disabled={downloadingId === q.id}
                      sx={{ bgcolor: 'primary.50' }}
                    >
                      {downloadingId === q.id ? <CircularProgress size={18} /> : <Download fontSize="small" />}
                    </IconButton>

                    {/* Edit */}
                    <IconButton
                      color="info"
                      size="small"
                      onClick={() => navigate(`/quotations/edit/${q.id}`)}
                      sx={{ bgcolor: 'grey.100' }}
                    >
                      <Edit fontSize="small" />
                    </IconButton>

                    {/* Delete */}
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
        /* Desktop Table */
        <Card elevation={2} sx={{ borderRadius: 3 }}>
          <CardContent sx={{ p: 0 }}>
            <TableContainer component={Paper} elevation={0} sx={{ borderRadius: 3 }}>
              <Table sx={{ minWidth: 700 }}>
                <TableHead sx={{ bgcolor: 'grey.100' }}>
                  <TableRow>
                    <TableCell sx={{ fontWeight: 700 }}>Quotation No</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Date</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Customer Name</TableCell>
                    <TableCell sx={{ fontWeight: 700 }}>Valid Until</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 700 }}>
                      Grand Total (₹)
                    </TableCell>
                    <TableCell align="center" sx={{ fontWeight: 700 }}>
                      Status
                    </TableCell>
                    <TableCell align="center" sx={{ fontWeight: 700 }}>
                      Actions
                    </TableCell>
                  </TableRow>
                </TableHead>

                <TableBody>
                  {quotations.map((q) => (
                    <TableRow key={q.id} hover>
                      <TableCell sx={{ fontWeight: 700, color: 'primary.main' }}>
                        {q.quotation_number}
                      </TableCell>
                      <TableCell>{new Date(q.quotation_date).toLocaleDateString('en-IN')}</TableCell>
                      <TableCell sx={{ fontWeight: 600 }}>{getCustomerDisplayName(q)}</TableCell>
                      <TableCell>
                        {q.valid_until ? new Date(q.valid_until).toLocaleDateString('en-IN') : '-'}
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
                            <IconButton color="info" size="small" onClick={() => navigate(`/quotations/edit/${q.id}`)}>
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
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          </CardContent>
        </Card>
      )}

      {/* Toast */}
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

export default QuotationHistory;
