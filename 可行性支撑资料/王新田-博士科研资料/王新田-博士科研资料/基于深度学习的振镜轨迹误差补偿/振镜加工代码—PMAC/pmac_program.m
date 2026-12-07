%close all
%clear all

writematrix(SS,'butterfly_original.txt');
fid = fopen('butterfly_original.txt','W');%打开flower文件，并可写
num=length(SS(:,1));

fprintf(fid, 'open prog original1 //蝴蝶\r\n');
fprintf(fid, 'coord[1].FeedTime=100;\r\n');
fprintf(fid, 'Coord[1].MaxFeedRate=1000;\r\n');
fprintf(fid, 'ta 0;\r\n');
fprintf(fid, 'ts 0;\r\n');
fprintf(fid, 'F(60);\r\n');
fprintf(fid, 'ABS;\r\n');
fprintf(fid, 'linear;\r\n');
fprintf(fid, 'X(0) Y(0)//低速回零\r\n');
fprintf(fid, 'Gather.Enable=2;\r\n');
for i=1:num
    fprintf(fid, 'X(%d) Y(%d);\r\n',S(i,2),S(i,1));%走轨迹
end
fprintf(fid, 'Gather.Enable=0;\r\n');
fprintf(fid, 'close\r\n');
fclose(fid);
