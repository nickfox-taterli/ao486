#pragma once
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "request.h"
#include "service.h"

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <winsock.h>
static int interrupted(void) { return WSAGetLastError()==WSAEINTR; }
#define SEND_FLAGS 0
#else
#include <sys/socket.h>
static int interrupted(void) { return errno==EINTR; }
#define SEND_FLAGS MSG_NOSIGNAL
#endif

static int send_all(int fd, const void *buf, size_t n) {
    const char *ptr = buf;
    while (n) {
        int len = send(fd, ptr, n, SEND_FLAGS);
        if (len<0 && interrupted()) continue;
        if (len<=0) return 0;
        ptr += len;
        n -= len;
    }
    return 1;
}

/* 首次读头时, 一起到的正文也要保留. */
static char *header(int fd, char *buf, size_t capacity, size_t *extra) {
    for (size_t n=0; n<capacity-1;) {
        int received = recv(fd, buf+n, capacity-1-n, 0);
        if (received<0 && interrupted()) continue;
        if (received<=0) return NULL;
        n += received;
        buf[n]=0;
        char *end=strstr(buf,"\r\n\r\n");
        if (end) {
            end[2]=0;
            *extra=n-(end+4-buf);
            return end+4;
        }
    }
    return NULL;
}

static size_t read_peer(int fd, int binary, uint32_t seed, void *data, size_t limit) {
    char buf[2048];
    int len=format_reply(buf,sizeof(buf),"GET /%s/%08x HTTP/1.0\r\nHost: " PS "\r\n"
                     "Connection: close\r\n\r\n",binary?"block":"probe",seed);
    if (len<=0 || len>=(int)sizeof(buf) || !send_all(fd,buf,len)) return 0;
    size_t got;
    char *body=header(fd,buf,sizeof(buf),&got);
    if (!body || !begins(buf,"HTTP/1.0 200 OK\r\n")) return 0;
    static const char key[]="\r\nContent-Length: ";
    const char *field=strstr(buf,key);
    if (!field) return 0;
    char *end;
    field+=sizeof(key)-1;
    if (*field<'0' || *field>'9' || strstr(field,key)) return 0;
    unsigned long total=strtoul(field,&end,10);
    if (*end!='\r' || total>limit || total<got) return 0;
    memcpy(data,body,got);
    while (got<total) {
        int n=recv(fd,(char *)data+got,total-got,0);
        if (n<0 && interrupted()) continue;
        if (n<=0) return 0;
        got+=n;
    }
    return got;
}
