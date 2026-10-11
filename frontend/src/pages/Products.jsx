import React, { useState, useEffect } from 'react';
import { useForm, Controller } from 'react-hook-form';
import {
  Box,
  Typography,
  Button,
  Card,
  CardContent,
  TextField,
  InputAdornment,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Paper,
  IconButton,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Grid,
  Snackbar,
  Alert,
  CircularProgress,
  MenuItem,
  Autocomplete
} from '@mui/material';
import {
  Add,
  Search,
  Edit,
  Delete
} from '@mui/icons-material';
import api from '../services/api';

const units = ['Meters', 'Pcs', 'Kgs', 'Rolls', 'Yards', 'Boxes'];
const gstRates = [0, 5, 12, 18, 28];
const commonGauges = ['', '20G', '24G', '28G', '30G'];
const commonYarnCounts = ['', '20s', '24s', '30s', '40s'];
const productTypes = ['Single Jersey', 'Loop Knit', 'S.T. Pique'];

const Products = () => {
  const [products, setProducts] = useState([]);
  const [search, setSearch] = useState('');
  const [loading, setLoading] = useState(true);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [selectedProduct, setSelectedProduct] = useState(null);

  // Toast notifications
  const [toast, setToast] = useState({ open: false, message: '', severity: 'success' });

  const { register, handleSubmit, reset, setValue, control, formState: { errors } } = useForm({
    defaultValues: {
      product_name: '',
      hsn: '998821',
      description: '',
      unit: 'Meters',
      color: '',
      gauge: '',
      yarn_count: '',
      loop_length: '',
      gst_percentage: 5,
      price: 0
    }
  });

  const fetchProducts = async (searchVal = '') => {
    setLoading(true);
    try {
      const response = await api.get(`/products?search=${searchVal}`);
      setProducts(response.data);
    } catch (err) {
      console.error(err);
      showToast('Failed to fetch products', 'error');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchProducts(search);
  }, [search]);

  const showToast = (message, severity = 'success') => {
    setToast({ open: true, message, severity });
  };

  const handleOpenDialog = (product = null) => {
    setSelectedProduct(product);
    if (product) {
      reset({
        ...product,
        hsn: (product.hsn && String(product.hsn).trim() !== '') ? product.hsn : '998821',
        color: product.color || ''
      });
    } else {
      reset({
        product_name: '',
        hsn: '998821',
        description: '',
        unit: 'Meters',
        color: '',
        gauge: '',
        yarn_count: '',
        loop_length: '',
        gst_percentage: 5,
        price: 0
      });
    }
    setDialogOpen(true);
  };

  const handleCloseDialog = () => {
    setDialogOpen(false);
    setSelectedProduct(null);
  };

  const onSubmit = async (data) => {
    try {
      // Cast numbers to proper types
      const payload = {
        ...data,
        hsn: (data.hsn && String(data.hsn).trim() !== '') ? String(data.hsn).trim() : '998821',
        price: parseFloat(data.price),
        gst_percentage: parseFloat(data.gst_percentage)
      };

      if (selectedProduct) {
        // Edit Product
        await api.put(`/products/${selectedProduct.id}`, payload);
        showToast('Product updated successfully');
      } else {
        // Add Product
        await api.post('/products', payload);
        showToast('Product added successfully');
      }
      fetchProducts(search);
      handleCloseDialog();
    } catch (err) {
      console.error(err);
      showToast(err.response?.data?.detail || 'Failed to save product', 'error');
    }
  };

  const handleDelete = async (id) => {
    if (window.confirm('Are you sure you want to delete this product?')) {
      try {
        await api.delete(`/products/${id}`);
        showToast('Product deleted successfully');
        fetchProducts(search);
      } catch (err) {
        console.error(err);
        showToast(err.response?.data?.detail || 'Failed to delete product', 'error');
      }
    }
  };

  return (
    <Box>
      <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: { xs: 'flex-start', sm: 'center' }, flexDirection: { xs: 'column', sm: 'row' }, gap: 2, mb: { xs: 2.5, sm: 4 } }}>
        <Box>
          <Typography variant="h4" sx={{ fontFamily: '"Outfit", sans-serif', fontWeight: 700, fontSize: { xs: '1.55rem', sm: '2.125rem' }, mb: 0.5 }}>
            Product Catalog
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Manage materials and job-work services with their unit, price, HSN / SAC, and GST configuration.
          </Typography>
        </Box>
        <Button
          variant="contained"
          startIcon={<Add />}
          onClick={() => handleOpenDialog()}
          sx={{ background: 'linear-gradient(45deg, #2563eb, #0d9488)', width: { xs: '100%', sm: 'auto' } }}
        >
          Add Product
        </Button>
      </Box>

      {/* Filter and Search */}
      <Card sx={{ mb: 4 }}>
        <CardContent sx={{ py: 2 }}>
          <TextField
            placeholder="Search by Product Name, HSN / SAC Code or Color..."
            fullWidth
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            InputProps={{
              startAdornment: (
                <InputAdornment position="start">
                  <Search color="action" />
                </InputAdornment>
              ),
            }}
          />
        </CardContent>
      </Card>

      {/* Main Table */}
      {loading ? (
        <Box sx={{ display: 'flex', justifyContent: 'center', py: 8 }}>
          <CircularProgress />
        </Box>
      ) : (
        <TableContainer component={Paper} sx={{ maxWidth: '100%' }}>
          <Table sx={{ minWidth: 650 }}>
            <TableHead sx={{ bgcolor: '#f8fafc' }}>
              <TableRow>
                <TableCell sx={{ fontWeight: 600 }}>Product Name</TableCell>
                <TableCell sx={{ fontWeight: 600 }}>HSN / SAC Code</TableCell>
                <TableCell sx={{ fontWeight: 600 }}>Color</TableCell>
                <TableCell sx={{ fontWeight: 600 }}>Yarn Count</TableCell>
                <TableCell sx={{ fontWeight: 600 }}>Gauge</TableCell>
                <TableCell sx={{ fontWeight: 600 }}>Loop Length (LL)</TableCell>
                <TableCell sx={{ fontWeight: 600 }}>Unit</TableCell>
                <TableCell align="right" sx={{ fontWeight: 600 }}>Base Price (INR)</TableCell>
                <TableCell align="right" sx={{ fontWeight: 600 }}>GST Rate</TableCell>
                <TableCell align="right" sx={{ fontWeight: 600 }}>Actions</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {products.length === 0 ? (
                <TableRow>
                  <TableCell colSpan={10} align="center" sx={{ py: 4, color: 'text.secondary' }}>
                    No products found. Click "Add Product" to populate details.
                  </TableCell>
                </TableRow>
              ) : (
                products.map((prod) => (
                  <TableRow key={prod.id} hover>
                    <TableCell sx={{ fontWeight: 600 }}>{prod.product_name}</TableCell>
                    <TableCell sx={{ fontFamily: 'monospace' }}>{prod.hsn || '-'}</TableCell>
                    <TableCell>{prod.color || '-'}</TableCell>
                    <TableCell>{prod.yarn_count || '-'}</TableCell>
                    <TableCell>{prod.gauge || '-'}</TableCell>
                    <TableCell>{prod.loop_length || '-'}</TableCell>
                    <TableCell>{prod.unit || 'Meters'}</TableCell>
                    <TableCell align="right" sx={{ fontWeight: 500 }}>
                      ₹{prod.price.toFixed(2)}
                    </TableCell>
                    <TableCell align="right">
                      {prod.gst_percentage}%
                    </TableCell>
                    <TableCell align="right">
                      <IconButton 
                        color="primary" 
                        size="small" 
                        title="Edit Product" 
                        onClick={() => handleOpenDialog(prod)}
                        sx={{ mr: 0.5 }}
                      >
                        <Edit />
                      </IconButton>
                      <IconButton 
                        color="error" 
                        size="small" 
                        title="Delete Product" 
                        onClick={() => handleDelete(prod.id)}
                      >
                        <Delete />
                      </IconButton>
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </TableContainer>
      )}

      {/* Add / Edit Dialog */}
      <Dialog open={dialogOpen} onClose={handleCloseDialog} maxWidth="sm" fullWidth>
        <DialogTitle sx={{ fontFamily: '"Outfit", sans-serif', fontWeight: 600 }}>
          {selectedProduct ? 'Edit Product Details' : 'Add New Product'}
        </DialogTitle>
        <DialogContent dividers>
          <form id="product-form" onSubmit={handleSubmit(onSubmit)}>
            <Grid container spacing={2}>
              <Grid item xs={12}>
                <Controller
                  name="product_name"
                  control={control}
                  rules={{ required: 'Product name is required' }}
                  render={({ field: { onChange, value }, fieldState: { error } }) => (
                    <Autocomplete
                      freeSolo
                      options={productTypes}
                      value={value || ''}
                      onChange={(event, newValue) => {
                        onChange(newValue);
                      }}
                      onInputChange={(event, newInputValue) => {
                        onChange(newInputValue);
                      }}
                      renderInput={(params) => (
                        <TextField
                          {...params}
                          label="Product / Service Name"
                          fullWidth
                          required
                          error={!!error}
                          helperText={error?.message}
                        />
                      )}
                    />
                  )}
                />
              </Grid>
              <Grid item xs={12} sm={6}>
                <TextField
                  label="HSN / SAC Code"
                  placeholder="998821"
                  helperText="Default: 998821"
                  fullWidth
                  {...register('hsn')}
                />
              </Grid>
              <Grid item xs={12} sm={6}>
                <TextField
                  label="Colour / Shade"
                  fullWidth
                  placeholder="e.g. Royal Blue, Crimson"
                  {...register('color')}
                />
              </Grid>
              <Grid item xs={12} sm={6}>
                <TextField
                  select
                  label="Yarn Count"
                  fullWidth
                  defaultValue=""
                  {...register('yarn_count')}
                >
                  {commonYarnCounts.map((val) => (
                    <MenuItem key={val} value={val}>
                      {val || 'None'}
                    </MenuItem>
                  ))}
                </TextField>
              </Grid>
              <Grid item xs={12} sm={6}>
                <TextField
                  select
                  label="Gauge"
                  fullWidth
                  defaultValue=""
                  {...register('gauge')}
                >
                  {commonGauges.map((val) => (
                    <MenuItem key={val} value={val}>
                      {val || 'None'}
                    </MenuItem>
                  ))}
                </TextField>
              </Grid>
              <Grid item xs={12} sm={6}>
                <TextField
                  label="Loop Length (LL)"
                  fullWidth
                  placeholder="e.g. 2.75"
                  {...register('loop_length')}
                />
              </Grid>
              <Grid item xs={12} sm={6}>
                <TextField
                  select
                  label="Measuring Unit"
                  fullWidth
                  defaultValue="Meters"
                  {...register('unit')}
                >
                  {units.map((unit) => (
                    <MenuItem key={unit} value={unit}>
                      {unit}
                    </MenuItem>
                  ))}
                </TextField>
              </Grid>
              <Grid item xs={12} sm={6}>
                <TextField
                  select
                  label="GST Percentage"
                  fullWidth
                  defaultValue={5}
                  {...register('gst_percentage')}
                >
                  {gstRates.map((rate) => (
                    <MenuItem key={rate} value={rate}>
                      {rate}%
                    </MenuItem>
                  ))}
                </TextField>
              </Grid>
              <Grid item xs={12}>
                <TextField
                  label="Base Price (Per Unit)"
                  type="number"
                  inputProps={{ step: "0.01", min: "0" }}
                  fullWidth
                  required
                  {...register('price', { required: 'Price is required' })}
                  error={!!errors.price}
                  helperText={errors.price?.message}
                />
              </Grid>
              <Grid item xs={12}>
                <TextField
                  label="Detailed Description"
                  fullWidth
                  multiline
                  rows={2}
                  {...register('description')}
                />
              </Grid>
            </Grid>
          </form>
        </DialogContent>
        <DialogActions>
          <Button onClick={handleCloseDialog} color="inherit">Cancel</Button>
          <Button type="submit" form="product-form" variant="contained" color="primary">
            Save Product
          </Button>
        </DialogActions>
      </Dialog>

      {/* Notifications Toast */}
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

export default Products;
