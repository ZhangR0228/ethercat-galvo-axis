clear all
Ts = 1/16000; %s
Tc = 2*Ts;
Lq = 11.8e-3/1.732; % h
Rg  = 2.8/1.732;   % omu
mg  = 6;   % kg
dg  = 0.001;  % Ns/m
Km = 32;   %电机的电磁力常数，单位为N/A
Keg = 21.4;  
% Vs/m
kvff =0;

c=-1000;
g=0.6;
yita=200;
r=0.1;
b=1/6;%质量的倒数


q=0.1;
B=0;
B1=0.5;
B2=0.4;

%%
%振镜参数
Lg=1.09e-4;
Rg=3.7; 
Ktg=2.79e-3;
Jg=1.8e-9;
dg=1e-6;
Keg=Ktg;
t=1e-5;

Kturn=8500;%轨迹到角度


