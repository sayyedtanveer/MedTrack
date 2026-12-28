import { lazy, Suspense } from "react"
/**
 * Sales Module Routes
 * Defines all routes for Sales Order, Client, and Price List management
 */

import { RouteObject } from 'react-router-dom';
const SalesDashboardPage = lazy(() => import("./pages/SalesDashboardPage"))
const SalesOrdersListPage = lazy(() => import("./pages/SalesOrdersListPage"))
const SalesOrderDetailPage = lazy(() => import("./pages/SalesOrderDetailPage"))
const SalesOrderFormPage = lazy(() => import("./pages/SalesOrderFormPage"))
const ClientsListPage = lazy(() => import("./pages/ClientsListPage"))
const ClientFormPage = lazy(() => import("./pages/ClientFormPage"))
const ClientHistoryPage = lazy(() => import("./pages/ClientHistoryPage"))
const PriceListsPage = lazy(() => import("./pages/PriceListsPage"))
const PriceListFormPage = lazy(() => import("./pages/PriceListFormPage"))
const PriceListDetailPage = lazy(() => import("./pages/PriceListDetailPage"))
const DeliveriesPage = lazy(() => import("./pages/DeliveriesPage"))
const NewDeliveryPage = lazy(() => import("./pages/NewDeliveryPage"))

const PageLoading = () => <div className="p-8 flex items-center justify-center">Loading...</div>

export const salesRoutes: RouteObject[] = [
  {
    path: 'sales',
    children: [
      {
        index: true,
        element: <Suspense fallback={<PageLoading />}><SalesDashboardPage /></Suspense>,
      },
      {
        path: 'orders',
        element: <Suspense fallback={<PageLoading />}><SalesOrdersListPage /></Suspense>,
      },
      {
        path: 'orders/new',
        element: <Suspense fallback={<PageLoading />}><SalesOrderFormPage /></Suspense>,
      },
      {
        path: 'orders/:id',
        element: <Suspense fallback={<PageLoading />}><SalesOrderDetailPage /></Suspense>,
      },
      {
        path: 'orders/:id/edit',
        element: <Suspense fallback={<PageLoading />}><SalesOrderFormPage /></Suspense>,
      },
      {
        path: 'clients',
        element: <Suspense fallback={<PageLoading />}><ClientsListPage /></Suspense>,
      },
      {
        path: 'clients/new',
        element: <Suspense fallback={<PageLoading />}><ClientFormPage /></Suspense>,
      },
      { path: 'clients/history', element: <Suspense fallback={<PageLoading />}><ClientHistoryPage /></Suspense> },
      { path: 'clients/:id', element: <Suspense fallback={<PageLoading />}><ClientHistoryPage /></Suspense> },
      {
        path: 'clients/:id/edit',
        element: <Suspense fallback={<PageLoading />}><ClientFormPage /></Suspense>,
      },
      {
        path: 'price-lists',
        element: <Suspense fallback={<PageLoading />}><PriceListsPage /></Suspense>,
      },
      {
        path: 'price-lists/new',
        element: <Suspense fallback={<PageLoading />}><PriceListFormPage /></Suspense>,
      },
      {
        path: 'price-lists/:id',
        element: <Suspense fallback={<PageLoading />}><PriceListDetailPage /></Suspense>,
      },
      {
        path: 'price-lists/:id/edit',
        element: <Suspense fallback={<PageLoading />}><PriceListFormPage /></Suspense>,
      },
      {
        path: 'orders/:id/delivery/new',
        element: <Suspense fallback={<PageLoading />}><NewDeliveryPage /></Suspense>,
      },
      {
        path: 'deliveries',
        element: <Suspense fallback={<PageLoading />}><DeliveriesPage /></Suspense>,
      },
    ],
  },
];

export default salesRoutes;
