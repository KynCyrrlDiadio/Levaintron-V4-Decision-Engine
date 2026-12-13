#!/usr/bin/env python3
"""
Return Chart Generator - Visualize returns trends
Create trend charts like crypto trading data for pattern analysis
"""

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from datetime import datetime, timedelta
import psycopg2
from psycopg2.extras import RealDictCursor
import os
from pathlib import Path


class ReturnChartGenerator:
    """Generate return trend charts"""
    
    def __init__(self, database_url=None, output_dir='./charts'):
        """Initialize chart generator"""
        if database_url is None:
            database_url = os.environ.get('DEMO_DATABASE_URL')
            if not database_url:
                raise ValueError("DEMO_DATABASE_URL environment variable not set")
        
        self.database_url = database_url
        self.conn = psycopg2.connect(database_url)
        self.cursor = self.conn.cursor(cursor_factory=RealDictCursor)
        
        self.output_dir = output_dir
        Path(self.output_dir).mkdir(parents=True, exist_ok=True)
    
    def plot_returns_over_time(self, product_id: str, days_back: int = 30) -> str:
        """
        Plot returns volume over time (like candlestick volume)
        
        Args:
            product_id: Product ID
            days_back: Number of days to chart
        
        Returns:
            Path to saved chart
        """
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=days_back)
        
        # Fetch daily returns
        self.cursor.execute('''
            SELECT observation_date, total_returned, day_of_week
            FROM return_patterns 
            WHERE product_id = %s AND observation_date BETWEEN %s AND %s
            ORDER BY observation_date ASC
        ''', (product_id, start_date, end_date))
        
        data = self.cursor.fetchall()
        
        if not data:
            return f"No data for product {product_id} in {days_back} days"
        
        dates = [row['observation_date'] for row in data]
        volumes = [row['total_returned'] for row in data]
        
        # Create figure with dual axis (like trading volume)
        fig, ax = plt.subplots(figsize=(14, 6))
        
        # Bar chart for volume
        colors = ['red' if v > 15 else 'orange' if v > 10 else 'green' for v in volumes]
        ax.bar(dates, volumes, color=colors, alpha=0.7, edgecolor='black', linewidth=1)
        
        # Add trend line
        z = [list(range(len(dates)))[i] for i in range(len(dates))]
        p = [volumes[i] for i in range(len(dates))]
        z_poly = [z[i] for i in range(len(z))]
        coeffs = self._fit_trend_line(z_poly, p)
        trend_line = [coeffs[0] * x + coeffs[1] for x in z_poly]
        ax.plot(dates, trend_line, 'b-', linewidth=2, label='Trend Line', alpha=0.8)
        
        # Formatting
        ax.set_xlabel('Date', fontsize=12, fontweight='bold')
        ax.set_ylabel('Units Returned', fontsize=12, fontweight='bold')
        ax.set_title(f'Product {product_id} - Returns Volume Over Time', 
                    fontsize=14, fontweight='bold')
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d'))
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=max(1, days_back // 10)))
        plt.xticks(rotation=45)
        ax.grid(True, alpha=0.3)
        ax.legend()
        
        # Color legend
        from matplotlib.patches import Patch
        legend_elements = [
            Patch(facecolor='red', alpha=0.7, label='High Returns (>15)'),
            Patch(facecolor='orange', alpha=0.7, label='Medium Returns (10-15)'),
            Patch(facecolor='green', alpha=0.7, label='Low Returns (<10)')
        ]
        ax.legend(handles=legend_elements, loc='upper left')
        
        plt.tight_layout()
        
        filename = f"{self.output_dir}/returns_volume_{product_id}_{datetime.now().strftime('%Y%m%d')}.png"
        plt.savefig(filename, dpi=100, bbox_inches='tight')
        plt.close()
        
        return filename
    
    def plot_returns_by_reason(self, product_id: str, days_back: int = 30) -> str:
        """
        Stacked area chart - returns by reason over time
        
        Args:
            product_id: Product ID
            days_back: Number of days to chart
        
        Returns:
            Path to saved chart
        """
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=days_back)
        
        # Fetch daily returns by reason
        self.cursor.execute('''
            SELECT observation_date, 
                   expired_qty, damaged_qty, customer_return_qty, overstock_qty
            FROM return_patterns 
            WHERE product_id = %s AND observation_date BETWEEN %s AND %s
            ORDER BY observation_date ASC
        ''', (product_id, start_date, end_date))
        
        data = self.cursor.fetchall()
        
        if not data:
            return f"No data for product {product_id}"
        
        dates = [row['observation_date'] for row in data]
        expired = [row['expired_qty'] or 0 for row in data]
        damaged = [row['damaged_qty'] or 0 for row in data]
        customer = [row['customer_return_qty'] or 0 for row in data]
        overstock = [row['overstock_qty'] or 0 for row in data]
        
        # Create stacked area chart
        fig, ax = plt.subplots(figsize=(14, 6))
        
        ax.stackplot(dates, expired, damaged, customer, overstock,
                    labels=['Expired', 'Damaged', 'Customer Return', 'Overstock'],
                    colors=['#FF6B6B', '#FFA500', '#4ECDC4', '#FFE66D'],
                    alpha=0.8)
        
        ax.set_xlabel('Date', fontsize=12, fontweight='bold')
        ax.set_ylabel('Units Returned', fontsize=12, fontweight='bold')
        ax.set_title(f'Product {product_id} - Returns Composition Over Time', 
                    fontsize=14, fontweight='bold')
        ax.xaxis.set_major_formatter(mdates.DateFormatter('%m-%d'))
        ax.xaxis.set_major_locator(mdates.DayLocator(interval=max(1, days_back // 10)))
        plt.xticks(rotation=45)
        ax.legend(loc='upper left')
        ax.grid(True, alpha=0.3, axis='y')
        
        plt.tight_layout()
        
        filename = f"{self.output_dir}/returns_by_reason_{product_id}_{datetime.now().strftime('%Y%m%d')}.png"
        plt.savefig(filename, dpi=100, bbox_inches='tight')
        plt.close()
        
        return filename
    
    def plot_day_of_week_pattern(self, product_id: str, days_back: int = 30) -> str:
        """
        Day-of-week pattern chart - which days have highest returns
        
        Args:
            product_id: Product ID
            days_back: Number of days to analyze
        
        Returns:
            Path to saved chart
        """
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=days_back)
        
        # Fetch returns by day of week
        self.cursor.execute('''
            SELECT day_of_week, SUM(total_returned) as total_qty
            FROM return_patterns 
            WHERE product_id = %s AND observation_date BETWEEN %s AND %s
            GROUP BY day_of_week
            ORDER BY 
                CASE day_of_week
                    WHEN 'Monday' THEN 1
                    WHEN 'Tuesday' THEN 2
                    WHEN 'Wednesday' THEN 3
                    WHEN 'Thursday' THEN 4
                    WHEN 'Friday' THEN 5
                    WHEN 'Saturday' THEN 6
                    WHEN 'Sunday' THEN 7
                END
        ''', (product_id, start_date, end_date))
        
        data = self.cursor.fetchall()
        
        if not data:
            return f"No data for product {product_id}"
        
        days = [row['day_of_week'] for row in data]
        quantities = [row['total_qty'] for row in data]
        
        # Create bar chart
        fig, ax = plt.subplots(figsize=(12, 6))
        
        colors = ['red' if q == max(quantities) else 'blue' if q == min(quantities) else 'skyblue' 
                 for q in quantities]
        bars = ax.bar(days, quantities, color=colors, alpha=0.7, edgecolor='black', linewidth=1.5)
        
        # Add value labels on bars
        for bar in bars:
            height = bar.get_height()
            ax.text(bar.get_x() + bar.get_width()/2., height,
                   f'{int(height)}',
                   ha='center', va='bottom', fontweight='bold')
        
        ax.set_xlabel('Day of Week', fontsize=12, fontweight='bold')
        ax.set_ylabel('Total Units Returned', fontsize=12, fontweight='bold')
        ax.set_title(f'Product {product_id} - Returns by Day of Week (Last {days_back} days)', 
                    fontsize=14, fontweight='bold')
        ax.grid(True, alpha=0.3, axis='y')
        
        plt.tight_layout()
        
        filename = f"{self.output_dir}/returns_by_day_{product_id}_{datetime.now().strftime('%Y%m%d')}.png"
        plt.savefig(filename, dpi=100, bbox_inches='tight')
        plt.close()
        
        return filename
    
    def plot_batch_age_vs_returns(self, product_id: str, days_back: int = 30) -> str:
        """
        Scatter plot - batch age vs return quantity
        Shows if older/newer batches have more returns
        
        Args:
            product_id: Product ID
            days_back: Number of days to analyze
        
        Returns:
            Path to saved chart
        """
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=days_back)
        
        # Fetch all returns with batch age
        self.cursor.execute('''
            SELECT batch_age_days, quantity_returned
            FROM return_events 
            WHERE product_id = %s AND return_date BETWEEN %s AND %s
        ''', (product_id, start_date, end_date))
        
        data = self.cursor.fetchall()
        
        if not data:
            return f"No data for product {product_id}"
        
        batch_ages = [row['batch_age_days'] for row in data]
        quantities = [row['quantity_returned'] for row in data]
        
        # Create scatter plot
        fig, ax = plt.subplots(figsize=(12, 6))
        
        scatter = ax.scatter(batch_ages, quantities, s=100, alpha=0.6, c=batch_ages, 
                           cmap='RdYlGn_r', edgecolor='black', linewidth=1)
        
        # Add trend line
        z_poly = batch_ages[:]
        p = quantities[:]
        if len(z_poly) > 1:
            coeffs = self._fit_trend_line(z_poly, p)
            trend_x = sorted(set(batch_ages))
            trend_y = [coeffs[0] * x + coeffs[1] for x in trend_x]
            ax.plot(trend_x, trend_y, 'r--', linewidth=2, label='Trend Line', alpha=0.8)
        
        ax.set_xlabel('Batch Age (days)', fontsize=12, fontweight='bold')
        ax.set_ylabel('Units Returned', fontsize=12, fontweight='bold')
        ax.set_title(f'Product {product_id} - Batch Age vs Returns (Last {days_back} days)', 
                    fontsize=14, fontweight='bold')
        ax.grid(True, alpha=0.3)
        ax.legend()
        
        # Add colorbar
        cbar = plt.colorbar(scatter, ax=ax)
        cbar.set_label('Batch Age (days)', fontweight='bold')
        
        plt.tight_layout()
        
        filename = f"{self.output_dir}/batch_age_vs_returns_{product_id}_{datetime.now().strftime('%Y%m%d')}.png"
        plt.savefig(filename, dpi=100, bbox_inches='tight')
        plt.close()
        
        return filename
    
    @staticmethod
    def _fit_trend_line(x_data, y_data):
        """Fit simple linear trend line"""
        n = len(x_data)
        if n < 2:
            return [0, sum(y_data) / n if n > 0 else 0]
        
        mean_x = sum(x_data) / n
        mean_y = sum(y_data) / n
        
        numerator = sum((x_data[i] - mean_x) * (y_data[i] - mean_y) for i in range(n))
        denominator = sum((x_data[i] - mean_x) ** 2 for i in range(n))
        
        if denominator == 0:
            return [0, mean_y]
        
        slope = numerator / denominator
        intercept = mean_y - slope * mean_x
        
        return [slope, intercept]
    
    def close(self):
        """Close database connection"""
        if self.cursor:
            self.cursor.close()
        if self.conn:
            self.conn.close()
