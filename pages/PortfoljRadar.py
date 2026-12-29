import streamlit as st
from portfolio_ui import render

st.set_page_config(page_title='PortföljRadar AI',page_icon='💼',layout='wide')
if st.button('← AktieRadar',key='pr_return'):
    st.switch_page('app.py')
render()
